import argparse
import hashlib
import json
import os
import subprocess
import time
from dataclasses import asdict, replace
from pathlib import Path

from rtl_opt.analysis import analyze
from rtl_opt.baseline import make_mutant
from rtl_opt.config import load_config
from rtl_opt.evaluation import evaluate
from rtl_opt.graph import RunContext
from rtl_opt.models import Metrics
from rtl_opt.search import improves
from rtl_opt.storage import write_json
from rtl_opt.verification import validate, verify_candidate, run_protocol
from rtl_opt.quality import check_comb_equivalence

if __package__:
    from .demo_contracts import adapt_stimulus, demo_contract, substitute
else:
    from demo_contracts import adapt_stimulus, demo_contract, substitute


REVISION = "f6380d5996c515b34ae791de821a6c04987f6cec"
LEGACY_REVISION = "54e669c5331a593c8c903cc47411b367291c0f32"
CASES = (
    ("barrel", "barrel_v1_mux.v", "barrel_shifter", None, 0),
    ("fp_round", "fp_round_v1.v", "fp_rounding", None, 0),
    ("fixed_sub", "fixed_sub_v1.v", "fixed_point_subtractor", None, 0),
    ("div16", "div16_v1.v", "div_16bit", None, 0),
    ("accu", "accu_v1.v", "verified_accu", "rst_n", 0),
    ("lifo", "lifo_v1.v", "LIFObuffer", "Rst", 1),
    ("adder64", "adder64_v1_pipe.v", "verified_adder_64bit", "rst_n", 0),
    ("radix2_div", "radix2_div_v1.v", "verified_radix2_div", "rst", 1),
)
MUTATIONS = {
    "barrel": ("(sel)?in1:in0", "(sel)?in0:in1"),
    "accu": ("valid_out <= 1;", "valid_out <= 0;"),
    "fp_round": ("round_up = abs_value_i[0];", "round_up = ~abs_value_i[0];"),
    "fixed_sub": ("assign c = res;", "assign c = {~res[N-1], res[N-2:0]};"),
    "div16": ("(b_reg) < (initial_remainder)", "(b_reg) <= (initial_remainder)"),
    "lifo": ("dataOut = stack_mem[SP];", "dataOut = ~stack_mem[SP];"),
    "adder64": ("o_en <= stage3;", "o_en <= stage2;"),
    "radix2_div": ("data_go ? 1'b0 : res_valid;", "1'b0;"),
}


def step(row, label, action):
    started = time.monotonic()
    try:
        value = action()
        row[label] = (asdict(value) if hasattr(value, "__dataclass_fields__")
                      else value if isinstance(value, dict) else {"status": "OK"})
        row[label].setdefault("status", "OK")
    except (RuntimeError, ValueError, OSError, KeyError) as exc:
        value = None
        row[label] = {"status": getattr(exc, "status", "ERROR"), "message": str(exc)}
    row[label]["seconds"] = round(time.monotonic() - started, 3)
    return value


def load_prior_map(path, selected):
    """Resolve explicit, case-keyed run directories relative to the map."""
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict) or not data or not set(data) <= selected:
        raise ValueError("Expected a nonempty object keyed by selected upstream case IDs")
    result = {}
    for key, value in data.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid prior directory for {key}")
        root = (path.parent / value).resolve()
        if not (root / "manifest.json").is_file():
            raise ValueError(f"Missing prior manifest for {key}")
        result[key] = root
    return result


def run_case(cfg, work, row, mode, prior=None):
    if prior is not None:
        row["run"] = RunContext(cfg, "replay", from_run=prior).run()
        return
    if mode == "structural" or mode.startswith("live"):
        row["run"] = RunContext(cfg, "structural" if mode == "structural" else "optimize").run()
        return
    timeout = lambda: cfg.tool_timeout
    profile = step(row, "analyze", lambda: analyze(cfg, cfg.sources, work / "analysis"))
    if mode != "mock":
        step(row, "evaluate", lambda: evaluate(cfg, cfg.sources, work / "evaluation", timeout))
    if profile is None:
        return
    if mode != "mock":
        step(row, "self", lambda: validate(cfg, profile, cfg.sources, work / "self", timeout))
    if mode == "strict":
        return
    equivalent = make_mutant(cfg, profile, work, invert=False)
    bad = work / "directed_mutant.v"
    source = Path(cfg.sources[0]).read_text(encoding="utf-8")
    if row["case"] == "adder64" and cfg.parameter_checks:
        # The fixed-width wrapper cannot be elaborated with additional parameters.
        # Use an equivalent rewrite that retains the original parameter interface.
        equivalent.write_text(substitute(source, "o_en <= stage3;", "o_en <= stage3 & 1'b1;"),
                              encoding="utf-8")
    before, after = MUTATIONS[row["case"]]
    if row["case"] == "div16":
        source = substitute(source, before, after, 2)
    else:
        source = substitute(source, before, after)
    bad.write_text(source, encoding="utf-8")
    if mode == "baseline":
        step(row, "equivalent", lambda: verify_candidate(cfg, profile, [str(equivalent)],
                                                 work / "equivalent", timeout))
        step(row, "mutant", lambda: validate(cfg, profile, [str(bad)], work / "mutant", timeout))
        if profile.sequential:
            step(row, "negative_protocol", lambda: run_protocol(
                cfg, profile, [str(bad)], work / "negative_protocol", timeout))
        else:
            step(row, "negative_formal", lambda: check_comb_equivalence(
                cfg, cfg.sources, [str(bad)], work / "negative_formal", timeout))
        step(row, "run", lambda: RunContext(cfg, "baseline").run())
    else:
        cfg = replace(cfg, llm=replace(cfg.llm, mock_responses=[str(bad), str(equivalent)]),
                      budget=replace(cfg.budget, max_candidates=2, max_calls=3))
        run = step(row, "run", lambda: RunContext(cfg).run())
        if (run and len(run["candidates"]) == 2 and run["final_metrics"]
                and run["candidates"][0]["metrics"]):
            repaired, duplicate = run["candidates"]
            initial_path = (Path(run["run_dir"]) / "candidates" / repaired["id"] /
                            "r0" / "validation" / "validation.json")
            initial = json.loads(initial_path.read_text(encoding="utf-8"))
            baseline, measured = Metrics(**run["baseline_metrics"]), Metrics(**repaired["metrics"])
            accepted = (improves(measured, baseline, baseline, cfg.max_delay_ps)
                        and (not cfg.sta or (repaired.get("setup") or {}).get("status") == "STA_PASS"))
            checks = {"rejected_bad": initial["status"] == "MISMATCH",
                      "repair_passed": repaired["repairs"] == 1 and
                      repaired["validation"].get("status") == "PASS",
                      "deduplicated": duplicate["status"] == "DUPLICATE",
                      "final_selection": run["best_id"] == (repaired["id"] if accepted else "baseline")
                      and run["status"] == ("IMPROVED" if accepted else "NO_IMPROVEMENT")
                      and run["validation_level"] == ("PROTOCOL_PASS" if profile.sequential else
                          "FORMAL_PASS" if accepted else "SIM_PASS"),
                      "verified": repaired["validation"]["validation_level"] ==
                          ("PROTOCOL_PASS" if profile.sequential else "FORMAL_PASS")}
            row["mock_checks"] = {"status": "PASS" if all(checks.values()) else "FAIL", **checks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["strict", "baseline", "mock", "structural", "live-single", "live-multi"])
    parser.add_argument("--checkout", type=Path, default=Path("third_party/opti_demo"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--liberty", type=Path,
                        default=Path("third_party/nangate45/NangateOpenCellLibrary_typical.lib"))
    parser.add_argument("--case", action="append", choices=[
        alias for index, (name, *_) in enumerate(CASES, 1) for alias in (f"case{index}", name)
    ])
    parser.add_argument("--structural-candidates", type=int, default=0, choices=range(9),
                        help="Number of deterministic proposals before model requests")
    parser.add_argument("--adaptive-budget", action="store_true",
                        help="Stop before another expensive attempt on stagnant designs")
    parser.add_argument("--sta", help="OpenSTA executable for Agent setup checks")
    parser.add_argument("--sta-period-ns", type=float, default=10.0)
    parser.add_argument("--max-delay-ps", type=float)
    parser.add_argument("--no-strategy", action="store_true", help="Disable strategy planning and delta feedback, retaining the same validation rules")
    parser.add_argument("--model")
    parser.add_argument("--thinking", choices=["enabled", "disabled"], default="disabled")
    parser.add_argument("--max-output-tokens", type=int)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--repair-once", action="store_true", help="Allow one repair in live-single")
    parser.add_argument("--endpoint", default="https://api.deepseek.com")
    parser.add_argument("--prior-map", type=Path,
                        help="Structural mode only. Replay listed cases instead of generating them.")
    args = parser.parse_args()
    priors = {}
    if args.prior_map:
        if args.mode != "structural":
            parser.error("--prior-map requires structural mode")
        selected = {f"case{i}" for i, (name, *_) in enumerate(CASES, 1)
                    if not args.case or {name, f"case{i}"} & set(args.case)}
        try:
            priors = load_prior_map(args.prior_map, selected)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if args.structural_candidates and args.mode not in ("structural", "live-single", "live-multi"):
        parser.error("Structural candidates require structural or live mode")
    if (args.mode == "strict" and args.sta) or (not args.sta and args.sta_period_ns != 10.0):
        parser.error("Use --sta with an Agent mode for setup checking")
    checkout, out = args.checkout.resolve(), args.out.resolve()
    if args.mode.startswith("live"):
        missing = [name for name, value in (("--model", args.model),
                                            ("LLM4RTL_API_KEY", os.environ.get("LLM4RTL_API_KEY")))
                   if not value]
        if missing:
            write_json(out / "preflight.json", {"status": "BLOCKED", "mode": args.mode,
                                               "missing": missing, "requests": 0})
            parser.error("Live runs require " + " and ".join(missing))
    actual = subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"],
                                     text=True).strip()
    dirty = subprocess.check_output(
        ["git", "-C", checkout, "status", "--porcelain", "--", "case"], text=True)
    if actual not in (REVISION, LEGACY_REVISION) or dirty:
        parser.error(f"Expected unmodified benchmark files at {REVISION} or {LEGACY_REVISION}")
    case_root = checkout / "case"
    rows = []
    for index, (name, filename, top, reset, active) in enumerate(CASES, 1):
        upstream_id = f"case{index}"
        if args.case and not ({name, upstream_id} & set(args.case)):
            continue
        work = out / name
        work.mkdir(parents=True, exist_ok=True)
        if actual == REVISION:
            src = case_root / upstream_id / "rtl.v"
            upstream_tb = case_root / "tb" / f"{upstream_id}_tb.v"
        else:
            src = case_root / "bench" / name / filename
            upstream_tb = case_root / "bench/tb" / f"stim_{name}.v"
        inputs = {"sources": [str(src)], "top": top, "clock": "clk" if reset else None,
                  "reset": reset, "reset_active": active, "liberty": str(args.liberty.resolve()),
                  "use_strategy": not args.no_strategy, "structural_candidates": args.structural_candidates,
                  "sta": args.sta, "sta_period_ns": args.sta_period_ns,
                  "max_delay_ps": args.max_delay_ps, "area_unit": "um^2", "output_dir": str(work / "runs")}
        row = {"case": name, "upstream_case": upstream_id, "top": top, "directory": str(work),
               "source_path": src.relative_to(checkout).as_posix(),
               "stimulus_path": upstream_tb.relative_to(checkout).as_posix(),
               "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
               "stimulus_sha256": hashlib.sha256(upstream_tb.read_bytes()).hexdigest()}

        def configure():
            if args.mode != "strict":
                adapted = work / "stimulus.v"
                adapt_stimulus(name, upstream_tb, adapted)
                inputs["testbench"] = str(adapted)
                inputs.update(demo_contract(name))
            if name == "div16" and (args.mode == "structural" or args.mode.startswith("live")):
                inputs["formal_timeout"] = 120
            if args.mode.startswith("live"):
                single = args.mode == "live-single"
                inputs["llm"] = {"backend": "deepseek", "model": args.model,
                                 "thinking": args.thinking,
                                 "base_url": args.endpoint, "max_retries": args.max_retries}
                if args.max_output_tokens is not None:
                    inputs["llm"]["max_output_tokens"] = args.max_output_tokens
                inputs["budget"] = {"adaptive": args.adaptive_budget,
                                    "max_candidates": (1 if single else 3) + args.structural_candidates,
                                    "max_calls": 1 + int(args.repair_once) if single else 3,
                                    "max_repairs": int(args.repair_once or not single)}
            config_path = work / "config.json"
            write_json(config_path, inputs)
            return load_config(config_path)

        cfg = step(row, "configure", configure)
        if cfg is not None:
            step(row, "execution", lambda: run_case(cfg, work, row, args.mode, priors.get(upstream_id)))
        rows.append(row)
        write_json(out / "summary.json", {
            "revision": actual, "mode": "portfolio" if priors else args.mode,
            "replay_cases": sorted(priors), "cases": rows})
        print(top, {name: value["status"] for name, value in row.items()
                    if isinstance(value, dict) and "status" in value}, flush=True)
    expected = {"configure": "OK", "analyze": "OK", "evaluate": "OK", "self": "PASS",
                "equivalent": "PASS", "mutant": "MISMATCH", "execution": "OK"}
    if args.mode == "structural" or args.mode.startswith("live"):
        return int(any(row.get("run", {}).get("status") not in ("IMPROVED", "NO_IMPROVEMENT")
                       for row in rows))
    if args.mode == "mock":
        expected = {"configure": "OK", "analyze": "OK", "execution": "OK", "mock_checks": "PASS"}
    if args.mode == "strict":
        expected.pop("equivalent")
        expected.pop("mutant")
    elif args.mode == "baseline":
        expected["run"] = "BASELINE_OK"
        for row in rows:
            if row.get("analyze", {}).get("sequential"):
                if (row.get("negative_protocol", {}).get("status") != "MISMATCH"
                        or row.get("equivalent", {}).get("validation_level") != "PROTOCOL_PASS"):
                    return 1
            elif (row.get("negative_formal", {}).get("formal_status") != "FAILED"
                  or row.get("equivalent", {}).get("validation_level") != "FORMAL_PASS"):
                return 1
    return int(any(row.get(key, {}).get("status") != status
                   for row in rows for key, status in expected.items()))


if __name__ == "__main__":
    raise SystemExit(main())
