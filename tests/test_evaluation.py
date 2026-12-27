import pytest
from rtl_opt.evaluation import metrics_from_netlist
from rtl_opt.models import PipelineError, Metrics
from rtl_opt.search import improves
from rtl_opt.evaluation import mapped_depth


def test_unknown_cell_is_not_zero_area():
    netlist = {"modules": {"top": {"cells": {"x": {"type": "$dff"}}}}}
    with pytest.raises(PipelineError, match="Unknown|unknown"):
        metrics_from_netlist(netlist, "top", {"AND": 1}, "(length=3)", "unit", "v1")


def test_missing_depth_is_not_accepted():
    netlist = {"modules": {"top": {"cells": {"x": {"type": "AND"}}}}}
    with pytest.raises(PipelineError, match="Missing"):
        metrics_from_netlist(netlist, "top", {"AND": 1}, "", "unit", "v1")


def test_selection_respects_constraint_and_evaluator():
    from dataclasses import replace
    from rtl_opt.search import timing_status

    base = Metrics(10, 5, "unit", "same", 10, est_delay_ps=379.29)
    cand = replace(base, area=9)
    assert improves(cand, base, base)
    assert not improves(replace(cand, depth=6), base, base)
    assert not improves(replace(cand, evaluator_id="other"), base, base)
    assert not improves(base, base, base)
    slow = replace(cand, est_delay_ps=436.98)
    assert not improves(slow, base, base)
    assert timing_status(slow, base) == "TIMING_RISK"
    assert improves(slow, base, base, 437)
    assert not improves(cand, base, base, 379)
    for value in (None, float("nan"), float("inf"), -1):
        missing = replace(cand, est_delay_ps=value)
        assert timing_status(missing, base) == "TIMING_UNKNOWN"
        assert not improves(missing, base, base)
        assert not improves(cand, missing, missing)


def test_missing_arc_is_unknown():
    from rtl_opt.evaluation import mapped_timing_ps
    inv = {"type": "INV", "port_directions": {"A": "input", "Y": "output"},
           "connections": {"A": [1], "Y": [2]}}
    mod = {"ports": {"a": {"direction": "input", "bits": [1]}}, "cells": {"inv": inv}}
    lib = {"sequential": set(), "arcs": {"INV": {("B", "Y"): ([1], [1])}}}
    assert mapped_timing_ps(mod, lib) is None


def test_sequential_feedback_is_cut_at_register():
    def cell(kind, a, y):
        return {"type": kind, "port_directions": {"A": "input", "Y": "output"},
                "connections": {"A": [a], "Y": [y]}}
    module = {"ports": {}, "cells": {"ff": cell("DFF", 2, 1), "not": cell("INV", 1, 2)}}
    assert mapped_depth(module, {"DFF"}) == 1
    with pytest.raises(PipelineError, match="cycle"):
        mapped_depth(module, set())
