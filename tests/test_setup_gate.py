import json
import shutil
from pathlib import Path

import pytest

from conftest import ROOT
from rtl_opt import graph, sta
from rtl_opt.config import load_config
from rtl_opt.models import PipelineError


@pytest.mark.parametrize("values", [
    {"sta": ""}, {"sta": True}, {"sta": "sta", "clock_edge": "negedge"},
    {"sta_period_ns": False}, {"sta_period_ns": 0}, {"sta_period_ns": float("inf")},
])
def test_invalid_setup_config(tmp_path, values):
    cfg = load_config(ROOT / "configs/smoke_comb.json")
    path = tmp_path / "run.json"
    path.write_text(json.dumps({**cfg.public_dict(), **values}))
    with pytest.raises(PipelineError, match="OpenSTA|sta_period_ns"):
        load_config(path)


def test_negative_zero_is_not_a_pass():
    with pytest.raises(ValueError):
        sta.parse_setup("-0.000000 slack (VIOLATED)", 10)


@pytest.mark.parametrize("failure", ["reject", "drift", "tool", "unmet"])
def test_setup_gate_rechecks_original_on_failure(tmp_path, failure, monkeypatch):
    if not all(shutil.which(t) for t in ("yosys", "yosys-abc", "iverilog", "vvp")):
        pytest.skip("EDA tools not available")
    if not (ROOT / "third_party/nangate45/NangateOpenCellLibrary_typical.lib").is_file():
        pytest.skip("Fetch the example library first")
    cfg = load_config(ROOT / "configs/smoke_comb.json")
    cfg.output_dir = str(tmp_path)
    cfg.budget.max_candidates = 1
    cfg.sta = "stub"
    cfg.sta_period_ns = 1
    monkeypatch.setattr(graph, "doctor", lambda *a: {"model": {"status": "MOCK"}})
    calls = []

    def measure(mapped, expected, config, work, exe, period, timeout):
        calls.append(work.parent.name)
        assert timeout() > 0 and expected and mapped.exists()
        if failure == "tool" and len(calls) == 2:
            raise ValueError("No paths found")
        slack = {"reject": [.6, .599841, .6], "tool": [.6, .7, .6],
                 "drift": [.6, .7, .601, .6], "unmet": [-.1, -.01, -.1]}[failure]
        v = slack[len(calls) - 1]
        return {"slack_ns": v, "met": v >= 0, "required_period_ps": round(1000*(period-v), 3)}

    monkeypatch.setattr(sta, "measure", measure)
    run = graph.RunContext(cfg).run()
    assert run["best_id"] == "baseline", run
    assert run["final_setup"] == run["baseline_setup"] and run["final_evidence"]["status"] == "PASS"
    assert len(calls) == (4 if failure == "drift" else 3)
    record = run["candidates"][0]
    if failure == "drift":
        path = Path(run["run_dir"]) / "final/recheck-0/recheck.json"
        assert record["status"] == "IMPROVED" and json.loads(path.read_text())["status"] == "STA_DRIFT"
    elif failure == "tool":
        assert record["status"] == "STA_ERROR"
        assert run["status"] == "ERROR_WITH_VALIDATED_FALLBACK"
    elif failure == "unmet":
        assert run["status"] == "STA_CONSTRAINT_UNMET" and run["setup_status"] == "STA_RISK"
    else:
        assert record["status"] == "STA_RISK" and record["setup"]["delta_ps"] == .159
        assert run["status"] == "NO_IMPROVEMENT"


def test_strict_split_and_divisor_encoding():
    for d in range(256):
        for x in range(512):
            lo = x & 255
            assert bool((x >> 8) or lo > d) == (x > d)
            assert (lo - d) % 256 == (x - d) % 256
        for signed in (False, True):
            neg = (256 | d) if signed and d >= 128 else (-d) % 512
            low = d if signed and d >= 128 else (-d) % 256
            for remainder in range(256):
                assert (neg + remainder >= 512) == bool(d and low + remainder >= 256)
                assert (neg + remainder) % 256 == (low + remainder) % 256
