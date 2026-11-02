def improves(metrics, baseline, best):
    return (metrics.evaluator_id == baseline.evaluator_id == best.evaluator_id
            and metrics.depth <= baseline.depth
            and metrics.area < best.area - 1e-9)


def stop_reason(state, cfg, budget):
    if budget.remaining() <= 0:
        return "WALL_TIME"
    if budget.calls >= cfg.budget.max_calls:
        return "CALL_LIMIT"
    if budget.tokens >= cfg.budget.max_tokens:
        return "TOKEN_LIMIT"
    if len(state.candidates) >= cfg.budget.max_candidates:
        return "CANDIDATE_LIMIT"
    if state.no_gain >= cfg.budget.patience:
        return "PATIENCE"
    return ""
