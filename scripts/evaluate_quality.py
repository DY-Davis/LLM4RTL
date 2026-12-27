"""Audit netlist quality (area breakdown, Liberty NLDM delay, dual-flow check,
combinational formal check) and generate three-tier internal score predictions."""
import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path

from rtl_opt.config import RunConfig
from rtl_opt.analysis import analyze
from rtl_opt.verification import verify_candidate

if __package__:
    from .demo_contracts import adapt_stimulus, demo_contract
else:
    from demo_contracts import adapt_stimulus, demo_contract
from rtl_opt.evaluation import evaluate
from rtl_opt.quality import (
    classify_netlist_gain,
    evaluate_demo_compat,
    predict_course_scores,
)
from rtl_opt.storage import write_json

PUBLIC_CASES = (
    ("case1", "barrel", "barrel_shifter", "comb", None, 0, 10.0),
    ("case2", "fp_round", "fp_rounding", "comb", None, 0, 15.0),
    ("case3", "fixed_sub", "fixed_point_subtractor", "comb", None, 0, 35.0),
    ("case4", "div16", "div_16bit", "comb", None, 0, 35.0),
    ("case5", "accu", "verified_accu", "seq", "rst_n", 0, 15.0),
    ("case6", "lifo", "LIFObuffer", "seq", "Rst", 1, 15.0),
    ("case7", "adder64", "verified_adder_64bit", "seq", "rst_n", 0, 15.0),
    ("case8", "radix2_div", "verified_radix2_div", "seq", "rst", 1, 20.0),
)


def main():
    parser = argparse.ArgumentParser(description="Netlist quality audit and internal score prediction")
    parser.add_argument("--checkout", type=Path, default=Path("third_party/opti_demo"))
    parser.add_argument("--liberty", type=Path,
                        default=Path("third_party/nangate45/NangateOpenCellLibrary_typical.lib"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--candidate", action="append", default=[],
                        help="Optional caseN=/path/to/candidate.v override to audit against baseline")
    parser.add_argument("--max-delay-ps", type=float, help="Optional positive estimated delay cap in ps")
    parser.add_argument("--check-formal", action="store_true",
                        help="Compatibility flag. All combinational candidates now require SAT.")
    args = parser.parse_args()

    import math
    if args.max_delay_ps is not None and (not math.isfinite(args.max_delay_ps) or args.max_delay_ps <= 0):
        parser.error("--max-delay-ps must be finite and positive")
    overrides = {}
    for item in args.candidate:
        case_id, path = item.split("=", 1)
        overrides[case_id.strip()] = str(Path(path).resolve())

    checkout = args.checkout.resolve()
    liberty = str(args.liberty.resolve())
    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    score_inputs = []
    for case_id, alias, top, category, reset, active, headroom in PUBLIC_CASES:
        src = str((checkout / "case" / case_id / "rtl.v").resolve())
        cfg = RunConfig(
            sources=[src], top=top, liberty=liberty,
            clock="clk" if reset else None, reset=reset, reset_active=active,
            area_unit="um^2", output_dir=str(out_dir / case_id),
        )
        timeout = lambda: cfg.tool_timeout
        base_m = evaluate(cfg, [src], out_dir / case_id / "base_main", timeout)
        base_demo = evaluate_demo_compat(cfg, [src], out_dir / case_id / "base_demo", timeout)

        cand_path = overrides.get(case_id) or overrides.get(alias)
        row = {
            "case": case_id,
            "alias": alias,
            "top": top,
            "category": category,
            "baseline_main": asdict(base_m),
            "baseline_demo": asdict(base_demo),
            "candidate_path": cand_path,
        }
        positive_gain = False
        area_gain_pct = 0.0
        delay_gain_pct = 0.0
        if cand_path:
            cand_m = evaluate(cfg, [cand_path], out_dir / case_id / "cand_main", timeout)
            cand_demo = evaluate_demo_compat(cfg, [cand_path], out_dir / case_id / "cand_demo", timeout)
            quality = classify_netlist_gain(base_m, cand_m, base_demo, cand_demo, args.max_delay_ps)
            row["candidate_main"] = asdict(cand_m)
            row["candidate_demo"] = asdict(cand_demo)
            row["quality"] = quality
            tb = out_dir / case_id / "stimulus.v"
            adapt_stimulus(alias, checkout / "case" / "tb" / f"{case_id}_tb.v", tb)
            cfg = replace(cfg, testbench=str(tb), **demo_contract(alias))
            profile = analyze(cfg, cfg.sources, out_dir / case_id / "reference")
            validation = verify_candidate(cfg, profile, [cand_path], out_dir / case_id / "validation", timeout)
            row["validation"] = asdict(validation)
            quality["metrics_accepted"] = quality["accepted"]
            positive_gain = quality["accepted"] and validation.status == "PASS"
            quality["accepted"] = positive_gain
            if validation.status != "PASS":
                quality["quality_grade"] = "UNVERIFIED"
            area_gain_pct = quality["area_gain_pct"]
            delay_gain_pct = quality["est_delay_gain_pct"] or 0.0
        rows.append(row)
        score_inputs.append({
            "case": case_id,
            "category": category,
            "positive_gain": positive_gain,
            "area_gain_pct": area_gain_pct,
            "delay_gain_pct": delay_gain_pct,
            "headroom_area_anchor": headroom,
        })
        print(
            f"{case_id} ({top}): area={base_m.area:.3f} (seq={base_m.seq_area:.1f}, "
            f"comb={base_m.comb_area:.1f}, ff={base_m.seq_cells}) depth={base_m.depth} "
            f"est_delay={base_m.est_delay_ps}ps | demo={base_demo.status} demo_area={base_demo.area} "
            f"demo_ltp={base_demo.ltp_depth}",
            flush=True,
        )

    prediction = predict_course_scores(score_inputs)
    report = {"cases": rows, "score_prediction": prediction}
    write_json(out_dir / "quality_audit.json", report)
    print(json.dumps(prediction["scenarios"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
