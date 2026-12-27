import shutil

import pytest

from conftest import ROOT
from rtl_opt.analysis import analyze
from rtl_opt.config import RunConfig
from rtl_opt.verification import simulate, validate


def test_lifo_reset_boundary_and_enable_protocol(tmp_path):
    reference = ROOT / "third_party/opti_demo/case/case6/rtl.v"
    if not reference.is_file() or not all(shutil.which(tool) for tool in ("yosys", "iverilog", "vvp")):
        pytest.skip("Numbered opti_demo checkout and EDA tools required")
    fixtures = ROOT / "tests/fixtures"
    cfg = RunConfig([str(reference)], "LIFObuffer", "", clock="clk", reset="Rst",
                    steps=16, testbench=str(fixtures / "lifo_protocol_tb.v"),
                    output_valid_markers={"dataOut": "__valid_data"})
    profile = analyze(cfg, cfg.sources, tmp_path / "reference")
    timeout = lambda: cfg.tool_timeout
    samples = simulate(cfg, profile, cfg.sources, tmp_path / "protocol", timeout)
    assert [sample["dataOut"] for _, sample in samples] == [
        None, "1001", None, None, None, None, None, None,
        None, None, "0100", "0100", "0100", "0011", "0010", "0001",
    ]
    assert [index for index, (_, sample) in enumerate(samples) if sample["FULL"] == "1"] == [8, 9]
    assert [index for index, (_, sample) in enumerate(samples) if sample["EMPTY"] == "1"] == [
        1, 2, 3, 4, 15,
    ]
    candidate = fixtures / "lifo_pointer_repair.v"
    result = validate(cfg, profile, [str(candidate)], tmp_path / "repaired", timeout)
    assert result.status == "PASS", result.message


def test_lifo_area_win_is_rejected_for_delay(tmp_path):
    from rtl_opt.graph import RunContext
    reference = ROOT / "third_party/opti_demo/case/case6/rtl.v"
    lib = ROOT / "third_party/nangate45/NangateOpenCellLibrary_typical.lib"
    if not (reference.exists() and lib.exists() and all(
            shutil.which(tool) for tool in ("yosys", "yosys-abc", "iverilog", "vvp"))):
        pytest.skip("Numbered demo, Nangate45 and EDA tools required")
    fixtures = ROOT / "tests/fixtures"
    cfg = RunConfig([str(reference)], "LIFObuffer", str(lib), clock="clk", reset="Rst",
                    steps=16, testbench=str(fixtures / "lifo_protocol_tb.v"),
                    output_valid_markers={"dataOut": "__valid_data"}, output_dir=str(tmp_path))
    cfg.llm.mock_responses = [str(fixtures / "lifo_pointer_repair.v")]
    cfg.budget.max_candidates = 1
    result = RunContext(cfg).run()
    cand = result["candidates"][0]
    assert cand["validation"]["status"] == "PASS"
    assert cand["metrics"]["area"] < result["baseline_metrics"]["area"]
    assert cand["metrics"]["est_delay_ps"] > result["delay_limit_ps"]
    assert cand["status"] == "TIMING_RISK"
    assert result["best_id"] == "baseline" and result["status"] == "NO_IMPROVEMENT"
    assert result["timing_status"] == "TIMING_PASS"


def test_full_flag_retained_during_enabled_reset(tmp_path):
    ref = ROOT / "third_party/opti_demo/case/case6/rtl.v"
    if not ref.is_file() or not all(shutil.which(t) for t in ("yosys", "iverilog", "vvp")):
        pytest.skip("Numbered demo and EDA tools required")
    cfg = RunConfig([str(ref)], "LIFObuffer", "", clock="clk", reset="Rst", steps=150,
                    testbench=str(ROOT / "benchmarks/protocols/lifo.v"),
                    output_valid_markers={"dataOut": "__valid_data"})
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    wrong = tmp_path / "cleared.v"
    wrong.write_text(ref.read_text().replace("SP = 3'd4;", "SP = 3'd4; FULL = 0;"))
    result = validate(cfg, profile, [str(wrong)], tmp_path / "check", lambda: 30)
    assert result.status == "MISMATCH" and result.samples == 148
    assert result.counterexample["port"] == "FULL"
