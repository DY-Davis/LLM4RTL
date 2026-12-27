import shutil
from pathlib import Path
import pytest

from conftest import ROOT
from rtl_opt.config import load_config
from rtl_opt.evaluation import evaluate, parse_liberty
from rtl_opt.models import Metrics
from rtl_opt.quality import (
    check_comb_equivalence,
    classify_netlist_gain,
    evaluate_demo_compat,
    predict_case_score,
    predict_course_scores,
)


def test_classify_netlist_gain_distinguishes_structural_and_jitter():
    base = Metrics(200.0, 10, "um^2", "e1", 100, seq_area=80.0, comb_area=120.0,
                   seq_cells=20, est_delay_ps=500.0)
    strong = Metrics(180.0, 10, "um^2", "e1", 90, seq_area=72.0, comb_area=108.0,
                     seq_cells=18, est_delay_ps=490.0)
    jitter = Metrics(199.5, 10, "um^2", "e1", 99, seq_area=80.0, comb_area=119.5,
                     seq_cells=20, est_delay_ps=499.0)
    worse = Metrics(205.0, 10, "um^2", "e1", 105, seq_area=80.0, comb_area=125.0,
                    seq_cells=20, est_delay_ps=500.0)

    r_strong = classify_netlist_gain(base, strong)
    assert r_strong["accepted"] and r_strong["quality_grade"] == "STRUCTURAL_GAIN"
    assert r_strong["ff_cells_delta"] == -2

    r_jitter = classify_netlist_gain(base, jitter)
    assert r_jitter["accepted"] and r_jitter["quality_grade"] == "MARGINAL_OR_JITTER"

    r_worse = classify_netlist_gain(base, worse)
    assert not r_worse["accepted"] and r_worse["quality_grade"] == "NO_GAIN"


def test_three_tier_score_prediction_bounds():
    zero = predict_case_score(
        positive_gain=False, area_gain_pct=0.0, delay_gain_pct=0.0,
        tokens=2000, runtime_seconds=12.0, a_weight=0.30,
    )
    assert zero["case_score_100"] == 0.0

    pos = predict_case_score(
        positive_gain=True, area_gain_pct=15.0, delay_gain_pct=5.0,
        tokens=12000, runtime_seconds=30.0, a_weight=0.30,
    )
    assert 30.0 < pos["case_score_100"] <= 100.0

    pred = predict_course_scores([
        {"case": "case1", "category": "comb", "positive_gain": True, "area_gain_pct": 10.0,
         "delay_gain_pct": 0.0, "tokens": 8000, "runtime_seconds": 20.0},
        {"case": "case5", "category": "seq", "positive_gain": False, "area_gain_pct": 0.0,
         "delay_gain_pct": 0.0, "tokens": 8000, "runtime_seconds": 20.0},
    ])
    assert pred["is_official_grade"] is False
    assert (pred["scenarios"]["pessimistic"]["predicted_total_100"]
            <= pred["scenarios"]["baseline"]["predicted_total_100"]
            <= pred["scenarios"]["optimistic"]["predicted_total_100"])


def test_real_eda_nldm_timing_dual_flow_and_comb_formal(tmp_path):
    if not all(shutil.which(t) for t in ("yosys", "yosys-abc")):
        pytest.skip("Yosys/ABC required")
    lib = ROOT / "third_party/nangate45/NangateOpenCellLibrary_typical.lib"
    if not lib.is_file():
        pytest.skip("Nangate45 Liberty required")

    # Liberty parser caching returns the same cached dict object.
    assert parse_liberty(lib) is parse_liberty(lib)

    cfg = load_config(ROOT / "configs/smoke_comb.json")
    timeout = lambda: 30.0
    base_m = evaluate(cfg, cfg.sources, tmp_path / "base", timeout)
    assert base_m.est_delay_ps is not None and base_m.est_delay_ps > 0
    assert base_m.seq_cells == 0 and base_m.seq_area == 0.0
    assert abs(base_m.comb_area - base_m.area) < 1e-2
    assert base_m.top_cells

    good = str(ROOT / "benchmarks/smoke/comb_good.v")
    bad = str(ROOT / "benchmarks/smoke/comb_bad.v")
    good_m = evaluate(cfg, [good], tmp_path / "good", timeout)
    demo_base = evaluate_demo_compat(cfg, cfg.sources, tmp_path / "demo_base", timeout)
    demo_good = evaluate_demo_compat(cfg, [good], tmp_path / "demo_good", timeout)
    assert demo_base.status == "OK" and demo_good.status == "OK"
    q = classify_netlist_gain(base_m, good_m, demo_base, demo_good)
    assert q["accepted"] and q["quality_grade"] == "STRUCTURAL_GAIN"
    assert isinstance(q["demo_compat_agrees"], bool) and q["demo_area_gain_pct"] is not None

    formal_ok = check_comb_equivalence(cfg, cfg.sources, [good], tmp_path / "formal_ok", timeout)
    assert formal_ok["formal_status"] == "PROVEN" and formal_ok["validation_upgrade"] == "FORMAL_PASS"
    formal_bad = check_comb_equivalence(cfg, cfg.sources, [bad], tmp_path / "formal_bad", timeout)
    assert formal_bad["formal_status"] == "FAILED"


def test_demo_parser_top_and_partial_area():
    from rtl_opt.quality import parse_demo_metrics
    log = r"""=== barrel_shifter ===
   Area for cell type \mux2X1 is unknown!
=== mux2X1 ===
   Chip area for module '\mux2X1': 1.862000
   Chip area for top module '\barrel_shifter': 44.688000
Longest topological path in barrel_shifter (length=3):
Longest topological path in mux2X1 (length=1):
"""
    result = parse_demo_metrics(log, "barrel_shifter")
    assert (result.status, result.area, result.ltp_depth) == ("OK", 44.688, 3)
    assert parse_demo_metrics(log, "barrel").status == "METRIC_ERROR"
    assert parse_demo_metrics(log.split("Longest")[0], "barrel_shifter").status == "METRIC_ERROR"
    partial = parse_demo_metrics(log + "Area for cell type $_DFF_P_ is unknown!", "barrel_shifter")
    assert partial.area is None and partial.status == "INCOMPLETE_AREA"
    assert partial.partial_area == 44.688 and partial.unknown_cells == ("$_DFF_P_",)
    base = Metrics(100, 5, "um", "e", 10, est_delay_ps=40)
    cand = Metrics(85, 4, "um", "e", 9, est_delay_ps=35)
    assert classify_netlist_gain(base, cand, partial, result)["demo_compat_agrees"] is None


def test_lifo_timing_gate():
    base = Metrics(237.272, 5, "um", "e", 150, est_delay_ps=379.29)
    cand = Metrics(235.676, 5, "um", "e", 142, est_delay_ps=436.98)
    result = classify_netlist_gain(base, cand)
    assert result["timing_status"] == "TIMING_RISK" and not result["accepted"]
    assert result["est_delay_gain_pct"] == -15.21


@pytest.mark.parametrize("status,log,expected", [
    ("TIMEOUT", "", "TIMEOUT"),
    ("ERROR", "syntax error", "UNKNOWN"),
    ("OK", "", "UNKNOWN"),
    ("OK", "SAT proof finished - no model found: SUCCESS!", "UNKNOWN"),
])
def test_missing_proof_never_upgrades(status, log, expected, tmp_path, monkeypatch):
    from rtl_opt.models import ToolResult
    cfg = load_config(ROOT / "configs/smoke_comb.json")
    cfg.formal_input_values = {"sel": [0, 1]}
    monkeypatch.setattr("rtl_opt.quality.run_tool", lambda *a: ToolResult(status, 0, 0, log, ""))
    proof = check_comb_equivalence(cfg, cfg.sources, cfg.sources, tmp_path, lambda: 10)
    assert proof["formal_status"] == expected
    assert proof["validation_upgrade"] is None


def test_formal_rejects_unsampled_difference(tmp_path):
    if not all(shutil.which(t) for t in ("yosys", "iverilog", "vvp")):
        pytest.skip("Yosys/Icarus required")
    from rtl_opt.analysis import analyze
    from rtl_opt.config import RunConfig
    from rtl_opt.verification import verify_candidate
    ref = ROOT / "benchmarks/smoke/comb.v"
    cfg = RunConfig([str(ref)], "comb", "", steps=8)
    candidate = tmp_path / "rare.v"
    candidate.write_text(ref.read_text().replace("sel ? a + b : a - b",
                         "(a == 77 && b == 83) ? 8'h00 : (sel ? a + b : a - b)"))
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    outcome = verify_candidate(cfg, profile, [str(candidate)], tmp_path / "verify", lambda: 20)
    assert outcome.samples == 8 and outcome.status == "FORMAL_FAIL"
    assert outcome.formal_status == "FAILED" and outcome.validation_level == "INCONCLUSIVE"
    assert "in_a" in outcome.message


@pytest.mark.parametrize("entry", ["benchmark_demo.py", "evaluate_quality.py"])
def test_demo_cli_starts(entry):
    import subprocess
    import sys
    import os
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / entry), "--help"],
                            cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0 and "--out" in result.stdout, result.stderr
