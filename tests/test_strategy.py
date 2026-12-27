import json
from dataclasses import replace
from pathlib import Path

from rtl_opt.graph import RunContext
from rtl_opt.models import CandidateRecord, DesignProfile, Metrics
from rtl_opt.strategy import describe_change, measure_change, plan_strategy


def test_features_and_rotation_without_design_names():
    metrics = Metrics(100, 10, "um", "x", 50, seq_area=75, seq_cells=12)
    profile = DesignProfile("anonymous", {}, True, {"$add": 4})
    plan = plan_strategy(profile, metrics, [])
    assert plan["id"] == "compact_pipeline" and plan["evidence"]["seq_area_pct"] == 75
    first = CandidateRecord("c1", "", "baseline", status="MEASURED", strategy=plan)
    assert plan_strategy(profile, metrics, [first])["id"] == "shared_arithmetic"
    first.status = "TIMING_RISK"
    assert plan_strategy(profile, metrics, [first])["id"] == "parallel_terms"
    first.status = "DUPLICATE"
    first.deltas = {"seq_cells": 1}
    assert plan_strategy(profile, metrics, [first])["id"] == "register_enable"
    profile.cell_types = {"$mux": 10, "$eq": 5}
    assert plan_strategy(profile, metrics, [])["id"] == "storage_writes"
    profile.sequential = False
    profile.cell_types = {"$lt": 4, "$sub": 4}
    assert plan_strategy(profile, metrics, [])["id"] == "carry_reuse"
    profile.cell_types = {}
    assert plan_strategy(profile, metrics, [])["id"] == "parallel_terms"


def test_parent_deltas_and_truncated_cell_counts():
    parent = Metrics(100, 10, "um", "x", 40, seq_area=40, comb_area=60,
                     seq_cells=10, est_delay_ps=300, top_cells={"DFF": 10, "NAND": 6})
    child = replace(parent, area=99, seq_cells=11, seq_area=44, comb_area=55,
                    est_delay_ps=340, top_cells={"DFF": 11, "INV": 4})
    delta = measure_change(parent, child)
    assert delta["common_cell_counts"] == {"DFF": 1}
    assert delta["area"] == -1 and delta["comb_area"] == -5 and delta["est_delay_ps"] == 40
    rec = CandidateRecord("c2", "", "c1", status="TIMING_RISK", strategy={"id": "storage_writes"},
                          metrics=vars(child), deltas=delta)
    assert "Delay exceeds" in describe_change(rec, parent, 300)
    assert "est_delay_ps" not in measure_change(parent, replace(child, est_delay_ps=None))


def test_plan_reaches_generation_repair_and_next_attempt(eda_case):
    cfg, _ = eda_case
    cfg.budget.max_candidates = 2
    run = RunContext(cfg).run()
    first, second = run["candidates"]
    root = Path(run["run_dir"]) / "candidates"
    plan = json.loads((root / "c001/strategy.json").read_text())
    assert plan == first["strategy"] and plan["id"] != second["strategy"]["id"]
    for attempt in ("r0", "r1"):
        assert plan["instruction"] in (root / "c001" / attempt / "prompt.txt").read_text()
    prompt = (root / "c002/r0/prompt.txt").read_text()
    assert first["feedback"] in prompt and "delta versus baseline" in prompt
    assert second["strategy"]["instruction"] in prompt
    assert "seq_area" in first["deltas"]


def test_strategy_control_keeps_old_prompt(eda_case):
    cfg, _ = eda_case
    cfg.use_strategy = False
    cfg.budget.max_candidates = 1
    run = RunContext(cfg).run()
    assert run["status"] in ("NO_IMPROVEMENT", "IMPROVED")
    assert not run["candidates"][0]["strategy"]
    for path in (Path(run["run_dir"]) / "candidates").rglob("prompt.txt"):
        assert "STRATEGY (" not in path.read_text()


def test_nondefault_port_width_is_checked(tmp_path):
    import shutil
    import pytest
    from rtl_opt.analysis import analyze
    from rtl_opt.config import RunConfig
    from rtl_opt.verification import verify_candidate
    if not all(shutil.which(t) for t in ("yosys", "iverilog", "vvp")):
        pytest.skip("Yosys and Icarus required")
    ref = tmp_path / "ref.v"
    ref.write_text("module m #(parameter W=8)(input [W-1:0] a, output y); "
                   "assign y=a[W-1]; endmodule")
    changed = tmp_path / "candidate.v"
    changed.write_text(ref.read_text().replace("a[W-1]", "a[7]"))
    cfg = RunConfig([str(ref)], "m", "", steps=16, parameter_checks=[{"W": 9}, {"W": 12}])
    profile = analyze(cfg, cfg.sources, tmp_path / "profile")
    bad = verify_candidate(cfg, profile, [str(changed)], tmp_path / "bad", lambda: 20)
    assert bad.formal_status == "PROVEN" and bad.status == "MISMATCH"
    assert bad.validation_level == "INCONCLUSIVE" and bad.counterexample
    assert "Parameter check" in bad.message and bad.parameter_results[0]["parameters"] == {"W": 9}
    changed.write_text(ref.read_text() + "\n")
    good = verify_candidate(cfg, profile, [str(changed)], tmp_path / "good", lambda: 20)
    assert good.status == "PASS" and len(good.parameter_results) == 2
    assert all(r["status"] == "PASS" and r["samples"] == 16 for r in good.parameter_results)
