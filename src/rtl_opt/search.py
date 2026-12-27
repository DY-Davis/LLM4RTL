import math


def timing_status(metrics, baseline, max_delay_ps=None):
    """Explicit constraint takes precedence over baseline non-regression."""
    limit = baseline.est_delay_ps if max_delay_ps is None else max_delay_ps
    delay = metrics.est_delay_ps
    if any(v is None or not math.isfinite(v) or v < 0 for v in (limit, delay)):
        return "TIMING_UNKNOWN"
    return "TIMING_PASS" if delay <= limit else "TIMING_RISK"


def improves(metrics, baseline, best, max_delay_ps=None):
    return (metrics.evaluator_id == baseline.evaluator_id == best.evaluator_id
            and metrics.depth <= baseline.depth
            and metrics.area < best.area - 1e-9
            and timing_status(metrics, baseline, max_delay_ps) == "TIMING_PASS")


def stop_reason(state, cfg, budget):
    if budget.remaining() <= 0:
        return "WALL_TIME"
    if budget.calls >= cfg.budget.max_calls:
        return "CALL_LIMIT"
    if budget.tokens >= cfg.budget.max_tokens:
        return "TOKEN_LIMIT"
    if cfg.budget.max_cost is not None and budget.cost_accounted >= cfg.budget.max_cost:
        return "COST_LIMIT"
    if len(state.candidates) >= cfg.budget.max_candidates:
        return "CANDIDATE_LIMIT"
    if state.no_gain >= cfg.budget.patience:
        return "PATIENCE"
    return ""
