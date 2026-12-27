import json

import pytest

from conftest import ROOT
from rtl_opt.config import load_config
from rtl_opt.graph import RunContext
from rtl_opt.models import PipelineError
from rtl_opt.structural import _arithmetic, proposals
from scripts.benchmark_demo import load_prior_map


@pytest.mark.parametrize("limit", [-1, True, 9, 2.5])
def test_invalid_structural_limit(tmp_path, limit):
    raw = json.loads((ROOT / "configs/smoke_comb.json").read_text())
    raw["structural_candidates"] = limit
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(raw))
    with pytest.raises(PipelineError, match="structural_candidates"):
        load_config(cfg)


def test_prior_map_is_explicit_and_relative(tmp_path):
    path = tmp_path / "priors.json"
    (tmp_path / "old").mkdir()
    (tmp_path / "old/manifest.json").write_text("{}")
    path.write_text('{"case1": "old"}')
    assert load_prior_map(path, {"case1"}) == {"case1": tmp_path / "old"}
    for invalid in [{}, {"case2": "old"}, {"case1": "missing"}, {"case1": None}]:
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            load_prior_map(path, {"case1"})


def test_narrow_trial_carry_and_strict_compare():
    for d in range(256):
        for r in range(256):
            for sign in (0, 1):
                word = (256 | d) if sign and d & 128 else (-d) % 512
                assert (r + word) >> 9 == (r + (word & 255)) >> 8
            for high in (0, 1):
                diff = (r - d) % 512
                borrow_test = high or ((diff >> 8) == 0 and r != d)
                split_test = high or (r >> 4) > (d >> 4) or (
                    r >> 4 == d >> 4 and (r & 15) > (d & 15))
                assert borrow_test == split_test == (256 * high + r > d)


def test_arithmetic_recovers_order_and_avoids_collisions():
    x, y = list(range(12)), list(range(12, 24))
    src = "module alt #(parameter SIZE=12)(input [SIZE-1:0] y,x,output [SIZE-1:0] s); endmodule"
    ports = {name: {"bits": bits, "direction": "input" if name != "s" else "output"}
             for name, bits in [("y", y), ("x", x), ("s", list(range(24, 36)))]}
    cells = {op: {"type": op, "connections": {"A": x[part], "B": y[part]}}
             for op, part in [("$sub", slice(-1)), ("$add", slice(-1)),
                              ("$gt", slice(-1)), ("$eq", slice(-1, None))]}
    module = {"ports": ports, "cells": cells}
    candidate = next(_arithmetic(module, "alt", src))
    assert "opt_W = SIZE-1" in candidate.rtl
    assert "opt_x=x[opt_W-1:0]" in candidate.rtl
    assert "assign s={opt_s,opt_low}" in candidate.rtl
    del cells["$gt"]
    assert not list(_arithmetic(module, "alt", src))


def test_opt_in_only():
    cfg = load_config(ROOT / "configs/smoke_comb.json")
    assert cfg.structural_candidates == 0
    assert proposals(cfg, None, None, 0) == []
    cfg.defines = {"FLAG": 1}
    assert proposals(cfg, None, None, 1) == []


def test_no_match_never_calls_model(eda_case, monkeypatch):
    cfg, _ = eda_case
    cfg.llm.backend, cfg.llm.model = "deepseek", "unused"
    monkeypatch.delenv("LLM4RTL_API_KEY", raising=False)
    result = RunContext(cfg, "structural").run()
    assert result["stop_reason"] == "NO_STRUCTURAL_MATCH"
    assert result["winner_origin"] == "baseline"
    assert result["budget"]["calls"] == 0
    assert result["final_evidence"]["status"] == "PASS"


def test_renamed_mux_hybrid_and_negative_control(eda_case, tmp_path):
    cfg, kind = eda_case
    wrong = kind == "seq"
    cfg.clock = cfg.reset = None
    cfg.top = "other_mux"
    source = tmp_path / "mux.v"
    rtl = """module other_mux(input [7:0] din, input [2:0] sh, output [7:0] dout);
    wire [7:0] t=sh[2] ? (din>>4) : din;
    wire [7:0] u=sh[1] ? (t>>2) : t;
    assign dout=sh[0] ? (u>>1) : u;
endmodule
"""
    source.write_text(rtl.replace(">>", "<<") if wrong else rtl)
    cfg.sources = [str(source)]
    cfg.llm.mock_responses = [str(source)]
    cfg.structural_candidates = 1
    cfg.budget.max_candidates = 2
    result = RunContext(cfg, "structural" if wrong else "optimize").run()
    assert result["structural_planned"] == result["structural_tested"] == 1
    first = result["candidates"][0]
    assert first["origin"] == "structural" and first["repairs"] == 0
    assert first["strategy"]["id"] == "shift_order"
    assert result["final_evidence"]["status"] == "PASS"
    if wrong:
        assert first["validation"]["status"] == "MISMATCH"
        assert result["winner_origin"] == "baseline"
        assert result["budget"]["calls"] == 0
    else:
        assert first["validation"]["validation_level"] == "FORMAL_PASS"
        assert result["budget"]["calls"] == 1
        assert result["candidates"][1]["origin"] == "mock"
        assert result["candidates"][1]["parent_id"] == (
            first["id"] if first["status"] == "IMPROVED" else "baseline")
