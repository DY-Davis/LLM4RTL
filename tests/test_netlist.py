from copy import deepcopy
from pathlib import Path

from rtl_opt.graph import RunContext
from rtl_opt.models import Metrics, DesignProfile, CandidateRecord
from rtl_opt.netlist import mapped_signature
from rtl_opt.strategy import plan_strategy


def example(offset=0, name="u"):
    def gate(kind, x, y, out):
        return {"type": kind, "port_directions": {"A": "input", "B": "input", "Q": "output"},
                "connections": {"A": [x], "B": [y], "Q": [out]}}
    return {"ports": {"i": {"direction": "input", "bits": [offset+1]},
                      "o": {"direction": "output", "bits": [offset+3]}},
            "cells": {name: gate("XOR", offset+1, offset+3, offset+2),
                      name+"r": gate("DFF", offset+2, "1", offset+3)}}


def test_feedback_netlist_ignores_instance_names_and_ids():
    mod = example(50, "renamed")
    mod["cells"] = dict(reversed(mod["cells"].items()))
    assert mapped_signature(mod) == mapped_signature(example()) is not None


def test_same_counts_do_not_mean_same_connectivity():
    original = example()
    mod = deepcopy(original)
    mod["cells"]["u"]["connections"]["B"] = [1]
    assert mapped_signature(original) != mapped_signature(mod)
    mod = deepcopy(original)
    mod["cells"]["ur"]["connections"]["B"] = ["0"]
    assert mapped_signature(original) != mapped_signature(mod)
    mod["cells"]["ur"]["connections"]["B"] = [999]
    assert mapped_signature(mod) is None


def test_storage_timing_risk_prefers_new_state_encoding():
    p = DesignProfile("anonymous", {}, True, {"$mux": 18, "$eq": 4, "$add": 1})
    m = Metrics(100, 5, "u", "e", 20)
    first = plan_strategy(p, m, [])
    rec = CandidateRecord("c1", "", "baseline", status="TIMING_RISK", strategy=first)
    assert first["id"] == "storage_writes"
    assert plan_strategy(p, m, [rec])["id"] == "state_encoding"


def test_identical_maps_stop_repeated_search(eda_case, tmp_path):
    cfg, _ = eda_case
    cfg.llm.mock_responses = []
    for i in range(3):
        path = tmp_path / f"variant{i}.v"
        path.write_text(Path(cfg.sources[0]).read_text() + f"\n// variant {i}\n")
        cfg.llm.mock_responses.append(str(path))
    result = RunContext(cfg).run()
    assert result["stop_reason"] == "REPEATED_NETLIST", result
    assert result["best_id"] == "baseline" and result["budget"]["calls"] == 2
    assert all(c["duplicate_of"] == "baseline" and c["status"] == "NETLIST_DUPLICATE"
               for c in result["candidates"])
