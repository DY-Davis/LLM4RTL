from rtl_opt.budget import adaptive_target, should_stop_exploring
from rtl_opt.models import CandidateRecord, DesignProfile, Metrics
from rtl_opt.strategy import plan_strategy


def test_arithmetic_selection():
    m = Metrics(100, 10, "um", "x", 100)
    for seq, ops, expected in [
        (False, {"$add":1, "$sub":1, "$gt":1, "$eq":1}, "sign_magnitude"),
        (False, {"$lt":9, "$sub":9, "$mux":20}, "strict_borrow"),
        (True, {"$xor":1, "$add":6, "$sdffe":8, "$mux":20}, "iteration_control"),
    ]:
        p = DesignProfile("arbitrary", {}, seq, ops)
        plan = plan_strategy(p, m, [])
        assert plan["id"] == expected
        prior = CandidateRecord("c1", "", "baseline", status="TIMING_RISK", strategy=plan)
        assert plan_strategy(p, m, [prior])["id"] != expected


def test_strict_digit_all_inputs():
    for divisor in range(256):
        for x in range(512):
            total = x + (255 - divisor)
            take = (total >> 8) != 0
            assert take == (x > divisor)
            if take:
                assert (total + 1) % 256 == (x - divisor) % 256


def test_conditional_negation():
    for v in range(256):
        for enabled in (False, True):
            y = sum((((v >> bit) & 1) ^ (enabled and bool(v & ((1 << bit)-1)))) << bit
                    for bit in range(8))
            assert y == (-v if enabled else v) % 256


def test_soft_limit_and_preserve_repair_or_smaller_area():
    m = Metrics(100, 10, "um", "x", 30)
    assert adaptive_target(m, 64000) == 4096
    assert adaptive_target(m, 1000) == 1000
    m.cells = 5000
    assert adaptive_target(m, 64000) == 16384
    a = CandidateRecord("a", "", "baseline", status="MEASURED")
    b = CandidateRecord("b", "", "baseline", status="NETLIST_DUPLICATE")
    assert not should_stop_exploring([a], 4000, 1, 4096)
    assert not should_stop_exploring([a,b], 2000, 2, 4096)
    assert should_stop_exploring([a,b], 3000, 2, 4096)
    for status in ("MISMATCH", "IMPROVED", "CANDIDATE_UNKNOWN"):
        b.status = status
        assert not should_stop_exploring([a,b], 6000, 2, 4096)
    b.status = "TIMING_RISK"
    b.deltas["area"] = -0.5
    assert not should_stop_exploring([a,b], 6000, 2, 4096)


def test_graph_budget_route_and_timeout(eda_case):
    from rtl_opt.graph import RunContext
    cfg, _ = eda_case
    cfg.budget.max_candidates = 3
    cfg.formal_timeout = 120
    ctx = RunContext(cfg)
    assert ctx.sat_timeout() == 120 and ctx.timeout() == 30
    ctx.state.candidates = [CandidateRecord(k, "", "baseline", status="MEASURED")
                            for k in ("a", "b")]
    ctx.budget.tokens, ctx.budget.calls = 3200, 2
    ctx.soft_limit = None
    assert ctx.route_start({}) == "generate"
    ctx.soft_limit = 4096
    ctx.budget.unknown_usage = True
    assert ctx.route_start({}) == "generate"
    ctx.budget.unknown_usage = False
    assert ctx.route_start({}) == "finalize"
    assert ctx.state.stop_reason == "ADAPTIVE_TOKEN_LIMIT"
    ctx.state.stop_reason = ""
    ctx.budget.calls = cfg.budget.max_calls
    assert ctx.route_start({}) == "finalize" and ctx.state.stop_reason == "CALL_LIMIT"


def test_soft_stop_still_revalidates(eda_case, monkeypatch):
    from pathlib import Path
    from rtl_opt.graph import RunContext

    cfg, _ = eda_case
    cfg.budget.max_candidates = 3
    cfg.budget.adaptive = True
    ctx = RunContext(cfg)

    def complete(prompt):
        reservation = ctx.budget.reserve(prompt, 512)
        usage = {"prompt_tokens": 1400, "completion_tokens": 200}
        ctx.budget.settle(reservation, {"usage": usage, "status": "MOCK"}, cfg.llm)
        return Path(cfg.sources[0]).read_text(encoding="utf8")

    monkeypatch.setattr(ctx.client, "complete", complete)
    result = ctx.run()
    assert result["stop_reason"] == "ADAPTIVE_TOKEN_LIMIT", result
    assert result["budget"]["calls"] == 2 and result["budget"]["tokens_accounted"] == 3200
    assert result["status"] == "NO_IMPROVEMENT"
    assert result["final_evidence"]["status"] == "PASS"
    assert result["baseline_metrics"] == result["final_metrics"]
