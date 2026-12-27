"""Compare paired live demo summaries with matched inputs, budgets and baselines."""
import argparse
import json
from collections import Counter
from pathlib import Path


def read(path):
    return Path(path).read_text(encoding="utf-8")


def collect(dirs, enabled):
    rows = {}
    for directory in dirs:
        batch = json.loads(read(directory / "summary.json"))
        for item in batch["cases"]:
            case = item["upstream_case"]
            if case in rows:
                raise ValueError(f"Duplicate row: {case}")
            run = item["run"]
            root = directory / item["case"] / "runs" / run["run_id"]
            cfg = json.loads(read(root / "config.json"))
            manifest = json.loads(read(root / "manifest.json"))
            if (cfg.pop("use_strategy") is not enabled or run["mode"] != "REAL_MODEL"
                    or run["status"] not in ("NO_IMPROVEMENT", "IMPROVED")
                    or run["final_evidence"]["status"] != "PASS"):
                raise ValueError(f"Incomplete or mislabeled live run: {root}")
            cfg.pop("output_dir")
            tb = cfg.pop("testbench")
            inputs = manifest["inputs"]
            inputs["adapted_stimulus"] = inputs.pop(tb)
            base = run["baseline_metrics"]
            final = run["final_metrics"]
            contract = [batch["revision"], batch["mode"], manifest["software_version"],
                        inputs, cfg, base, item["stimulus_sha256"]]
            budget = run["budget"]
            usage = [json.loads(line) for line in read(root / "usage.jsonl").splitlines()]
            if len(usage) != budget["calls"] or len(usage) > cfg["budget"]["max_calls"]:
                raise ValueError(f"Call ledger mismatch: {root}")
            if budget["token_usage_exact"]:
                if sum(u["usage"]["total_tokens"] for u in usage) != budget["tokens_accounted"]:
                    raise ValueError(f"Token ledger mismatch: {root}")
            totals = Counter(c["status"] for c in run["candidates"])
            rows[case] = (contract, {
                "run": run["run_id"], "status": run["status"], "selected": run["best_id"],
                "stop": run["stop_reason"], "calls": budget["calls"],
                "tokens": budget["tokens_accounted"] if budget["token_usage_exact"] else None,
                "seconds": round(budget["seconds"], 3), "statuses": dict(totals),
                "repairs": sum(c["repairs"] for c in run["candidates"]),
                "area": final["area"], "delay_ps": final["est_delay_ps"], "depth": final["depth"],
                "area_gain_pct": round(100*(1-final["area"]/base["area"]), 4),
                "delay_gain_pct": round(100*(1-final["est_delay_ps"]/base["est_delay_ps"]), 4)
                if base["est_delay_ps"] and final["est_delay_ps"] is not None else None,
            })
    return rows


def compare(on, off):
    if not on or on.keys() != off.keys():
        raise ValueError("Missing matching cases")
    report = {"cases": {}, "totals": {}}
    for case in sorted(on):
        if on[case][0] != off[case][0]:
            raise ValueError(f"Unmatched benchmark contract for {case}")
        report["cases"][case] = {"on": on[case][1], "off": off[case][1]}
    for label, group in (("on", on), ("off", off)):
        results = [r for _, r in group.values()]
        report["totals"][label] = {
            "improved": sum(r["status"] == "IMPROVED" for r in results),
            "calls": sum(r["calls"] for r in results),
            "tokens": sum(r["tokens"] for r in results) if all(r["tokens"] is not None for r in results) else None,
            "seconds_sum": round(sum(r["seconds"] for r in results), 3),
            "netlist_duplicates": sum(r["statuses"].get("NETLIST_DUPLICATE", 0) for r in results),
            "repairs": sum(r["repairs"] for r in results),
            "mean_area_gain_pct": round(sum(r["area_gain_pct"] for r in results)/len(results), 4),
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--on", type=Path, nargs="+", required=True)
    parser.add_argument("--off", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = compare(collect(args.on, True), collect(args.off, False))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["totals"], indent=2))
