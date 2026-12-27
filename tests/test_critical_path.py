import json
from pathlib import Path
import pytest

from rtl_opt.agent import strategy_block
from rtl_opt.critical_path import critical_path, path_hint
from rtl_opt.graph import RunContext
from rtl_opt.models import CandidateRecord, DesignProfile, Metrics, PipelineError
from rtl_opt.reuse import prior_candidate
from rtl_opt.strategy import plan_strategy


def test_extract_worst_path_and_cell_sink_count():
    log = """Startpoint: b[1] (input port clocked by core)
Endpoint: c[31] (output port clocked by core)
0.120123 0.220123 v _1_/Z (XOR2_X1)
0.000000 0.220123 ^ _2_/D (DFF_X1)
0.220123 data arrival time
0.200000 slack (MET)
"""
    cells = {"_1_": {"type": "XOR2_X1", "connections": {"Z": [1]},
                      "port_directions": {"Z": "output"}}}
    for i in range(2, 17):
        cells[f"_{i}_"] = {"type": "DFF_X1", "connections": {"D": [1]},
                           "port_directions": {"D": "input"}}
    mod = {"cells": cells}
    worst = log.replace("b[1]", "a[5]").replace("0.200000 slack (MET)", "-0.3 slack (VIOLATED)")
    path = critical_path(log + worst, mod)
    assert path["start"] == "a[5]" and path["end"] == "c[31]"
    assert path["most_loaded"]["sink_pins"] == 15 and path["stages"] == 1
    assert path["slowest"]["delay_ps"] == 120.123
    assert "Reduce control fanout" in path_hint({"critical_path": path})
    assert critical_path(log, {"cells": {}}) is None
    assert critical_path("No paths found", mod) is None
    assert not path_hint(None)


def test_long_path_selects_split_without_design_names():
    p = DesignProfile("anonymous", {}, False, {"$add": 1, "$gt": 1, "$eq": 1, "$sub": 1})
    m = Metrics(20, 25, "um", "test", 15)
    plan = plan_strategy(p, m, [], parent_setup={"critical_path": {"stages": 25}})
    assert plan["id"] == "split_arithmetic"
    assert "lo[K] ^ same" in strategy_block(plan)
    assert plan_strategy(p, m, [])["id"] == "sign_magnitude"


def test_split_low_carry_and_strict_comparison():
    for w in range(2, 7):
        for k in range(1, w):
            mask = (1 << k) - 1
            for x in range(1 << w):
                for y in range(1 << w):
                    a, b = x >> k, y >> k
                    diff = ((x & mask) - (y & mask)) % (2 << k)
                    gt = a > b or (a == b and 0 < diff <= mask)
                    assert gt == (x > y)
                    for sub in (0, 1):
                        lo = diff if sub else (x & mask) + (y & mask)
                        cin = (lo >> k) ^ sub
                        hi = a + (~b if sub else b) + cin
                        assert ((hi << k) | (lo & mask)) % (1 << w) == (x-y if sub else x+y) % (1 << w)


def test_diagnostic_path_cannot_enable_promotion(eda_case):
    cfg, _ = eda_case
    cfg.sta = "sta"
    ctx = RunContext(cfg)
    ctx.baseline = Metrics(20, 25, "um", "test", 15, est_delay_ps=150)
    c = CandidateRecord("c001", "", "baseline", validation={"status": "PASS"},
                        metrics=dict(vars(ctx.baseline), area=12), diagnostic_setup={"status": "STA_PASS"})
    assert not ctx.eligible(c)


def test_replay_rechecks_and_detects_changed_winner(eda_case):
    cfg, kind = eda_case
    if kind == "seq":
        # This fixture is a no-gain control.
        cfg.budget.max_candidates = 1
        r = RunContext(cfg, "baseline").run()
        with pytest.raises(PipelineError, match="validated improvement"):
            prior_candidate(r["run_dir"], cfg)
        return
    cfg.budget.max_candidates = 1
    first = RunContext(cfg).run()
    assert first["status"] == "IMPROVED"
    root = Path(first["run_dir"])
    replay = RunContext(cfg, "replay", from_run=root).run()
    assert replay["status"] == "IMPROVED" and replay["budget"]["calls"] == 0
    assert replay["mode"] == "REPLAY" and replay["validation_level"] == "FORMAL_PASS"
    assert replay["reuse"]["run_id"] == first["run_id"]
    assert (Path(replay["run_dir"]) / "final/recheck-0/evaluation/mapped.json").exists()
    manifest = json.loads((root / "manifest.json").read_text())
    manifest["inputs"][cfg.sources[0]] = "changed"
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(PipelineError, match="RTL differs"):
        prior_candidate(root, cfg)
    manifest["inputs"] = json.loads((Path(replay["run_dir"]) / "manifest.json").read_text())["inputs"]
    (root / "manifest.json").write_text(json.dumps(manifest))
    (root / "final/optimized.v").write_text("// corrupt")
    with pytest.raises(PipelineError, match="differs from its candidate"):
        prior_candidate(root, cfg)
