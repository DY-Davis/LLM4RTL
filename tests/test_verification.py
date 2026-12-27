from dataclasses import replace
from pathlib import Path
import pytest
from rtl_opt.analysis import analyze
from rtl_opt.baseline import run_baseline
from rtl_opt.models import PipelineError
from rtl_opt.stimulus import make_tb
from rtl_opt.verification import validate


def test_validity_marker_does_not_hide_unknown_when_enabled(tmp_path):
    import shutil
    from rtl_opt.config import RunConfig

    if not all(shutil.which(tool) for tool in ("yosys", "iverilog", "vvp")):
        pytest.skip("EDA tools not available")
    gold = tmp_path / "gold.v"
    gold.write_text("module demo(input sel, output y); assign y=sel ? 1'b1 : 1'bx; endmodule")
    bad = tmp_path / "bad.v"
    tb = tmp_path / "stimulus.v"
    tb.write_text("""
module tb;
  reg sel=0, __sample=0, __done=0;
  wire y;
  demo dut(sel, y);
  initial begin
    $dumpfile("__VCD__"); $dumpvars(0, tb);
    repeat (8) begin
      sel=~sel; #1; __sample=1; #1; __sample=0;
    end
    __done=1; #1; $finish;
  end
endmodule
""")
    cfg = RunConfig([str(gold)], "demo", "", steps=8, testbench=str(tb),
                    output_valid_markers={"y": "sel"})
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    assert validate(cfg, profile, cfg.sources, tmp_path / "self", lambda: 20).status == "PASS"
    for bit in ("x", "z"):
        bad.write_text(f"module demo(input sel, output y); assign y=1'b{bit}; endmodule")
        result = validate(cfg, profile, [str(bad)], tmp_path / f"bad-{bit}", lambda: 20)
        assert result.status == "CANDIDATE_UNKNOWN" and f"candidate {bit}" in result.message
        assert result.counterexample == {
            "port": "y", "trace": [{"sample": 0, "time_fs": result.counterexample["trace"][0]["time_fs"],
                                    "inputs": {"sel": "1"}, "reference": "1", "candidate": bit}],
        }
    plain = replace(cfg, output_valid_markers={})
    result = validate(plain, profile, cfg.sources, tmp_path / "unmasked", lambda: 20)
    assert result.status == "INCONCLUSIVE" and "Reference simulation" in result.message
    assert "sample 1" in result.message and result.counterexample is None


def test_real_design_and_observable_mutation(eda_case, tmp_path):
    cfg, kind = eda_case
    profile, metrics, validation = run_baseline(cfg, tmp_path / "baseline", lambda: 30)
    assert metrics.area > 0 and metrics.cells > 0
    assert validation.validation_level == "SIM_PASS"
    bad = Path(cfg.sources[0]).with_name(kind + "_bad.v")
    good = Path(cfg.sources[0]).with_name(kind + "_good.v")
    assert validate(cfg, profile, [str(bad)], tmp_path / "bad", lambda: 30).status == "MISMATCH"
    assert validate(cfg, profile, [str(good)], tmp_path / "good", lambda: 30).status == "PASS"


def test_invalid_external_tb_never_falls_back(eda_case, tmp_path):
    cfg, _ = eda_case
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    tb = tmp_path / "broken.v"
    tb.write_text("not a testbench")
    cfg.testbench = str(tb)
    result = validate(cfg, profile, cfg.sources, tmp_path / "validate", lambda: 20)
    assert result.status == "INCONCLUSIVE"
    assert not (tmp_path / "validate/gold/wave.vcd").exists()


def test_interface_change_rejected(eda_case, tmp_path):
    cfg, _ = eda_case
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    altered = tmp_path / "bad_interface.v"
    text = Path(cfg.sources[0]).read_text()
    text = (text.replace("output reg", "output reg signed", 1) if "output reg" in text
            else text.replace("output", "output signed", 1))
    altered.write_text(text)
    assert validate(cfg, profile, [str(altered)], tmp_path / "validation", lambda: 20).status == "INTERFACE_ERROR"


def test_multiclock_is_not_guessed(tmp_path):
    import shutil
    if not shutil.which("yosys"):
        pytest.skip("Yosys required")
    from rtl_opt.config import load_config
    from conftest import ROOT
    cfg = load_config(ROOT / "configs/smoke_seq.json")
    f = tmp_path / "two.v"
    f.write_text("module seq(input clk,rst_n,en,input [7:0] a,b,output reg[7:0] y);"
                 "always @(posedge clk) y[3:0]<=a[3:0];"
                 "always @(posedge en) y[7:4]<=b[7:4]; endmodule")
    with pytest.raises(PipelineError, match="clocks"):
        analyze(cfg, [str(f)], tmp_path / "analysis")


def test_async_memory_read_does_not_mask_real_write_clock_errors(tmp_path):
    import shutil
    from rtl_opt.config import RunConfig

    if not shutil.which("yosys"):
        pytest.skip("Yosys required")
    source = tmp_path / "memory.v"
    source.write_text("""
module memory(input clk, other_clk, rst, en,
              input [1:0] wa, ra, input [7:0] data,
              output [7:0] result, output reg active);
  reg [7:0] mem [0:3];
  always @(posedge clk)
    if (en) mem[wa] <= data;
  always @(posedge clk)
    if (rst) active <= 1'b0; else active <= en;
  assign result = mem[ra];
endmodule
""")
    cfg = RunConfig([str(source)], "memory", "", clock="clk", reset="rst")
    profile = analyze(cfg, cfg.sources, tmp_path / "right")
    assert any(name.startswith("$memrd") for name in profile.cell_types)
    original = source.read_text()
    source.write_text(original.replace("posedge clk", "negedge clk", 1))
    with pytest.raises(PipelineError, match="Clock edge"):
        analyze(cfg, cfg.sources, tmp_path / "wrong-edge")
    source.write_text(original.replace("posedge clk", "posedge other_clk", 1))
    with pytest.raises(PipelineError, match="Multiple/derived clocks"):
        analyze(cfg, cfg.sources, tmp_path / "wrong-clock")


def test_wide_inputs_are_generated(eda_case, tmp_path):
    cfg, _ = eda_case
    cfg = replace(cfg, top="wide", clock=None, reset=None)
    f = tmp_path / "wide.v"
    f.write_text("module wide(input [79:0] a,output [79:0] y); assign y=a; endmodule")
    cfg.sources = [str(f)]
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    tb = make_tb(cfg, profile, tmp_path / "v.vcd")
    assert "80'h" in tb and "rnd[" not in tb
    assert validate(cfg, profile, cfg.sources, tmp_path / "validation", lambda: 20).status == "PASS"


def test_unicode_space_ampersand_workdir(eda_case, tmp_path):
    cfg, _ = eda_case
    cfg.tb_module = "testbench"
    root = tmp_path / "中文 & space"
    profile = analyze(cfg, cfg.sources, root / "analysis")
    assert validate(cfg, profile, cfg.sources, root / "verify", lambda: 20).status == "PASS"


def test_reset_polarity_conflict(tmp_path):
    import shutil
    if not shutil.which("yosys"):
        pytest.skip("Yosys required")
    from rtl_opt.config import load_config
    from conftest import ROOT
    cfg = load_config(ROOT / "configs/smoke_seq.json")
    cfg.reset_active = 1
    with pytest.raises(PipelineError, match="polarity"):
        analyze(cfg, cfg.sources, tmp_path / "analysis")


def test_missing_clock_initialization_is_inconclusive(tmp_path):
    import shutil
    if not shutil.which("yosys") or not shutil.which("iverilog"):
        pytest.skip("EDA required")
    from rtl_opt.config import load_config
    from conftest import ROOT
    cfg = load_config(ROOT / "configs/smoke_seq.json")
    profile = analyze(cfg, cfg.sources, tmp_path / "analysis")
    text = make_tb(cfg, profile, "__VCD__")
    # Match the invalid free-running clock pattern from a naive TB generator.
    text = text.replace("clk = 0;", "").replace("#5 clk = 1;", "#5 clk = ~clk;")
    tb = tmp_path / "uninitialized_clock.v"
    tb.write_text(text)
    cfg.testbench = str(tb)
    assert validate(cfg, profile, cfg.sources, tmp_path / "validation", lambda: 20).status == "INCONCLUSIVE"
