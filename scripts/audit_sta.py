"""Audit existing demo baseline/final pairs without changing Agent decisions."""
import argparse
import json
from pathlib import Path

from rtl_opt.sta import measure
from rtl_opt.storage import file_hash, write_json


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def audit(root, run, work, sta, period):
    cfg = read(root / "config.json")
    lib = cfg["liberty"]
    if file_hash(lib) != read(root / "manifest.json")["inputs"][lib]:
        raise ValueError("Library drift")
    if run["final_evidence"]["status"] != "PASS":
        raise ValueError("Missing final validation")
    folders = [f for f in (root / "final").glob("recheck-*")
               if not (f / "recheck.json").exists() and (f / "evaluation/mapped.json").exists()]
    if len(folders) != 1:
        raise ValueError("No unique final mapping")
    result = {"library_sha256": file_hash(lib)}
    for key, folder in (("baseline", root / "baseline"), ("final", folders[0])):
        result[key] = measure(folder / "evaluation/mapped.json", run[key + "_metrics"]["netlist_id"],
                              cfg, work / key, sta, period)
    delta = result["final"]["required_period_ps"] - result["baseline"]["required_period_ps"]
    result["delta_ps"] = round(delta, 3)
    result["non_regression"] = delta <= 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batches", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sta", default="sta")
    parser.add_argument("--period-ns", type=float, default=10.0)
    args = parser.parse_args()
    rows = []
    for batch in args.batches:
        for item in read(batch / "summary.json")["cases"]:
            case, run = item["upstream_case"], item["run"]
            root = batch / item["case"] / "runs" / run["run_id"]
            row = {"case": case, "batch": batch.name, "run": run["run_id"], "best": run["best_id"]}
            try:
                row.update(audit(root, run, args.out / batch.name / case, args.sta, args.period_ns))
                row["status"] = "MEASURED"
            except (ValueError, OSError, KeyError, TypeError) as exc:
                row.update(status="UNKNOWN", error=str(exc))
            print(batch.name, case, row.get("delta_ps", row.get("error")))
            rows.append(row)
    write_json(args.out / "summary.json", {"period_ns": args.period_ns, "cases": rows})
    return int(not rows or any(r["status"] != "MEASURED" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
