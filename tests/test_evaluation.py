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
    base = Metrics(10, 5, "unit", "same", 10)
    assert improves(Metrics(9, 5, "unit", "same", 9), base, base)
    assert not improves(Metrics(8, 6, "unit", "same", 8), base, base)
    assert not improves(Metrics(8, 4, "unit", "other", 8), base, base)
    assert not improves(Metrics(10, 4, "unit", "same", 8), base, base)


def test_sequential_feedback_is_cut_at_register():
    def cell(kind, a, y):
        return {"type": kind, "port_directions": {"A": "input", "Y": "output"},
                "connections": {"A": [a], "Y": [y]}}
    module = {"ports": {}, "cells": {"ff": cell("DFF", 2, 1), "not": cell("INV", 1, 2)}}
    assert mapped_depth(module, {"DFF"}) == 1
    with pytest.raises(PipelineError, match="cycle"):
        mapped_depth(module, set())
