"""Counterfactual prefix replay for completed, retry-free demo request ledgers."""
import argparse
import json
from pathlib import Path

from rtl_opt.budget import adaptive_target, should_stop_exploring
from rtl_opt.models import CandidateRecord, Metrics
from rtl_opt.storage import write_json


def replay(run, limit, ledger):
    candidates = [CandidateRecord(**c) for c in run["candidates"]]
    budget = run["budget"]
    if (not candidates or not budget["token_usage_exact"] or len(ledger) != budget["calls"]
            or sum(1 + c.repairs for c in candidates) != len(ledger)
            or any(x["attempt"] or x["call"] != i or x["status"] != "OK"
                   for i, x in enumerate(ledger, 1))):
        raise ValueError("Replay requires complete, successful requests without retries")
    tokens = [entry["usage"]["total_tokens"] for entry in ledger]
    if sum(tokens) != budget["tokens_accounted"]:
        raise ValueError("Inconsistent token ledger")
    target = adaptive_target(Metrics(**run["baseline_metrics"]), limit)
    calls = 0
    for i, candidate in enumerate(candidates, 1):
        calls += 1 + candidate.repairs
        if should_stop_exploring(candidates[:i], sum(tokens[:calls]), calls, target):
            break
    return {"target": target, "calls": len(tokens), "tokens": sum(tokens),
            "skipped_calls": len(tokens) - calls, "skipped_tokens": sum(tokens[calls:]),
            "skipped_improvements": sum(c.status == "IMPROVED" for c in candidates[i:])}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("batches", nargs="+", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    rows = []
    for batch in args.batches:
        for item in json.loads((batch / "summary.json").read_text(encoding="utf8"))["cases"]:
            run = item["run"]
            root = batch / item["case"] / "runs" / run["run_id"]
            cfg = json.loads((root / "config.json").read_text(encoding="utf8"))
            if cfg["budget"].get("adaptive") or cfg["llm"]["max_retries"] != 0:
                raise ValueError("Expected fixed budget, zero retries")
            ledger = [json.loads(s) for s in (root / "usage.jsonl").read_text(encoding="utf8").splitlines()]
            stats = replay(run, cfg["budget"]["max_tokens"], ledger)
            rows.append(dict(stats, case=item["upstream_case"], batch=batch.name,
                             run=run["run_id"], status=run["status"]))
    totals = {k: sum(row[k] for row in rows)
              for k in ("calls", "tokens", "skipped_calls", "skipped_tokens", "skipped_improvements")}
    write_json(args.out, {"mode": "COUNTERFACTUAL", "totals": totals, "cases": rows})
    print(totals)


if __name__ == "__main__":
    main()
