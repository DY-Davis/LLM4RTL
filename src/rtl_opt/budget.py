import math
import time
from .models import PipelineError
from .storage import append_json


class Budget:
    def __init__(self, config, ledger):
        self.config, self.ledger = config, ledger
        self.started = time.monotonic()
        self.calls = self.tokens = self.reserved_tokens = 0
        self.unknown_usage = False
        self.cost = 0.0
        self.cost_known = True
        self.cost_accounted = self.pending_cost = 0.0

    def remaining(self, final=False):
        reserve = 0 if final else self.config.final_reserve_seconds
        return self.config.max_seconds - (time.monotonic() - self.started) - reserve

    def timeout(self, cap, final=False):
        remaining = self.remaining(final)
        if remaining <= 0:
            raise PipelineError("BUDGET_EXHAUSTED", "Wall-time limit")
        return min(cap, remaining)

    def reserve(self, prompt, output_limit, model=None):
        if self.calls >= self.config.max_calls:
            raise PipelineError("BUDGET_EXHAUSTED", "Model invocation limit")
        reservation = len(prompt.encode("utf-8")) + output_limit
        if self.tokens + self.reserved_tokens + reservation > self.config.max_tokens:
            raise PipelineError("BUDGET_EXHAUSTED", "Token reservation limit")
        self.pending_cost = 0.0
        if model and model.price_date and model.input_price_per_million is not None and model.output_price_per_million is not None:
            self.pending_cost = (len(prompt.encode("utf-8")) * model.input_price_per_million +
                                 output_limit * model.output_price_per_million) / 1_000_000
        if self.config.max_cost is not None and self.cost_accounted + self.pending_cost > self.config.max_cost:
            raise PipelineError("BUDGET_EXHAUSTED", "Cost reservation limit")
        self.timeout(1)
        self.calls += 1
        self.reserved_tokens += reservation
        return reservation

    def settle(self, reservation, record, model):
        usage = record.get("usage")
        known = (isinstance(usage, dict)
                 and type(usage.get("prompt_tokens")) is int
                 and type(usage.get("completion_tokens")) is int
                 and usage["prompt_tokens"] >= 0 and usage["completion_tokens"] >= 0)
        self.reserved_tokens -= reservation
        if known:
            reported_total = usage.get("total_tokens", 0)
            self.tokens += max(usage["prompt_tokens"] + usage["completion_tokens"],
                               reported_total if type(reported_total) is int else 0)
        else:
            self.tokens += reservation
            self.unknown_usage = True
        prices = [model.input_price_per_million, model.output_price_per_million]
        if known and all(p is not None for p in prices) and model.price_date:
            measured_cost = (usage["prompt_tokens"] * prices[0] +
                             usage["completion_tokens"] * prices[1]) / 1_000_000
            self.cost += measured_cost
            self.cost_accounted += measured_cost
        else:
            self.cost_known = False
            self.cost_accounted += self.pending_cost
        append_json(self.ledger, {**record, "call": self.calls,
                                 "reservation": reservation, "usage_known": known})

    def summary(self):
        return {"calls": self.calls, "tokens_accounted": self.tokens,
                "token_usage_exact": not self.unknown_usage,
                "token_budget_not_enforced": self.unknown_usage,
                "estimated_cost": self.cost if self.cost_known else None,
                "cost_accounted_for_limit": self.cost_accounted,
                "seconds": time.monotonic() - self.started}


def adaptive_target(baseline, hard_cap):
    """Soft exploration tokens, calibrated in mapped cells. Never grant extra tokens."""
    if baseline is None:
        return hard_cap
    return min(hard_cap, max(4096, min(16384, 3072 + 16 * baseline.cells)))


def should_stop_exploring(candidates, tokens, calls, target):
    """Check only between complete candidates. Repairs still use the original hard limits."""
    if len(candidates) < 2 or calls < 2:
        return False
    if any(c.status == "IMPROVED" for c in candidates):
        return False
    recent = candidates[-2:]
    if any(c.status not in ("MEASURED", "NETLIST_DUPLICATE", "DUPLICATE", "TIMING_RISK")
           for c in recent):
        return False
    if any(c.deltas.get("area", 0) < -1e-9 for c in recent):
        return False
    return tokens + math.ceil(tokens / calls) > target
