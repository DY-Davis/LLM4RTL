"""Export the smallest revalidated demo results under a strict setup guard."""
import argparse
import json
import shutil
from pathlib import Path

from rtl_opt.storage import file_hash, write_json


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def choose(rows):
    best = {}
    for row in rows:
        if (not row["met"] or row["delta_ps"] > 0
                or row["area"] >= row["base_area"] - 1e-9):
            continue
        key = row["case"]
        if key not in best or (row["area"], row["delta_ps"]) < (best[key]["area"], best[key]["delta_ps"]):
            best[key] = row
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("batches", nargs="+", type=Path)
    ap.add_argument("--audit", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    report = read(args.audit)
    timings = {t["run"]: t for t in report["cases"]}
    rows, contracts, files = [], {}, {}
    for batch in args.batches:
        data = read(batch / "summary.json")
        for item in data["cases"]:
            case, r = item["upstream_case"], item["run"]
            root = batch / item["case"] / "runs" / r["run_id"]
            sta = timings[r["run_id"]]
            if (sta["case"] != case or sta["batch"] != batch.name or sta["best"] != r["best_id"]
                    or sta["status"] != "MEASURED" or r["final_evidence"]["status"] != "PASS"):
                raise ValueError(f"Incomplete audit for {root}")
            cfg = read(root / "config.json")
            contract = [data["revision"], item["top"], item["source_sha256"], item["stimulus_sha256"],
                        r["baseline_metrics"], sta["baseline"], sta["library_sha256"],
                        cfg["clock"], cfg["reset"], cfg["parameter_checks"], cfg["protocol_steps"]]
            if contracts.setdefault(case, contract) != contract:
                raise ValueError(f"Incompatible input or baseline for {case}")
            if r["status"] != "IMPROVED":
                continue
            final = root / "final/optimized.v"
            candidate = next(c for c in r["candidates"] if c["id"] == r["best_id"])
            original = root / "candidates" / candidate["id"] / f"r{candidate['repairs']}" / "candidate.v"
            if file_hash(final) != file_hash(original):
                raise ValueError(f"Selected file changed in {root}")
            files[r["run_id"]] = final
            rows.append({"case": case, "run": r["run_id"], "batch": batch.name,
                         "best": r["best_id"], "sha256": file_hash(final),
                         "base_area": r["baseline_metrics"]["area"], "area": r["final_metrics"]["area"],
                         "met": sta["final"]["met"], "delta_ps": sta["delta_ps"],
                         "setup_ps": sta["final"]["required_period_ps"], "checks": r["final_evidence"]})
    selected = choose(rows)
    args.out.mkdir(parents=True, exist_ok=False)
    for case, row in selected.items():
        shutil.copyfile(files[row["run"]], args.out / f"{case}.v")
    write_json(args.out / "selection.json", {"period_ns": report["period_ns"],
               "selected": selected, "eligible_runs_before_sta": rows})
    print("Selected:", sorted(selected))


if __name__ == "__main__":
    main()
