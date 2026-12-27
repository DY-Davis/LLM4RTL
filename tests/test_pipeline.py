import json
from dataclasses import replace
from pathlib import Path
from rtl_opt.cli import main
from rtl_opt.graph import RunContext
from rtl_opt.models import PipelineError


def test_final_mapping_failure_falls_back(tmp_path, monkeypatch):
    import shutil
    import pytest
    from conftest import ROOT
    from rtl_opt import graph
    from rtl_opt.config import load_config

    if not all(shutil.which(tool) for tool in ("yosys", "yosys-abc", "iverilog", "vvp")):
        pytest.skip("EDA tools not available")
    if not (ROOT / "third_party/nangate45/NangateOpenCellLibrary_typical.lib").exists():
        pytest.skip("Run scripts/fetch_library.py first")
    cfg = load_config(ROOT / "configs/smoke_comb.json")
    cfg.output_dir = str(tmp_path / "runs")
    cfg.budget.max_candidates = 1
    original_evaluate = graph.evaluate

    def fail_first_recheck(cfg, sources, workdir, timeout):
        if workdir.parent.name == "recheck-0":
            raise PipelineError("EVAL_ERROR", "Injected final mapping failure")
        return original_evaluate(cfg, sources, workdir, timeout)

    monkeypatch.setattr(graph, "evaluate", fail_first_recheck)
    result = RunContext(cfg).run()
    assert result["candidates"][0]["status"] == "IMPROVED"
    assert result["status"] == "NO_IMPROVEMENT", result
    assert result["best_id"] == "baseline"
    root = Path(result["run_dir"]) / "final"
    recorded = json.loads((root / "recheck-0/recheck.json").read_text())
    assert recorded["status"] == "EVAL_ERROR"
    assert (root / "recheck-1/evaluation").is_dir()


def test_repair_and_final_recheck(eda_case):
    cfg, kind = eda_case
    cfg.budget.max_candidates = 2
    result = RunContext(cfg).run()
    assert result["status"] in ("IMPROVED", "NO_IMPROVEMENT"), result
    assert result["mode"] == "MOCK"
    assert result["validation_level"] == ("FORMAL_PASS" if kind == "comb" else "SIM_PASS")
    assert result["budget"]["calls"] >= 2
    assert result["candidates"][0]["repairs"] == 1
    assert result["candidates"][0]["validation"]["status"] == "PASS"
    assert result["candidates"][-1]["status"] == "DUPLICATE"
    root = Path(result["run_dir"])
    assert (root / "final/optimized.v").exists()
    assert (root / "report.md").exists()
    events = (root / "events.jsonl").read_text()
    assert '"stage": "repair"' in events and '"stage": "finalize"' in events


def test_missing_model_key_fails_before_generation(eda_case, monkeypatch):
    cfg, _ = eda_case
    cfg.llm.backend, cfg.llm.model = "deepseek", "explicit-model"
    monkeypatch.delenv("LLM4RTL_API_KEY", raising=False)
    result = RunContext(cfg).run()
    assert result["status"] == "MODEL_CONFIG_ERROR"
    assert result["budget"]["calls"] == 0
    assert not result["candidates"]


def test_batch_config_failure_isolated(eda_case, tmp_path, monkeypatch):
    cfg, kind = eda_case
    from rtl_opt.storage import write_json
    good = tmp_path / "good.json"
    cfg.budget.max_candidates = 1
    write_json(good, cfg.public_dict())
    output = tmp_path / "batch.json"
    code = main(["batch", "--configs", str(tmp_path / "missing.json"), str(good),
                 "--output", str(output)])
    results = json.loads(output.read_text())
    assert code == 1 and len(results) == 2
    assert results[0]["status"] == "CONFIG_ERROR"
    assert results[1]["validation_level"] == ("FORMAL_PASS" if kind == "comb" else "SIM_PASS")


def test_call_limit_prevents_repair_and_preserves_original(eda_case):
    cfg, _ = eda_case
    cfg.budget.max_calls = 1
    result = RunContext(cfg).run()
    assert result["status"] == "NO_IMPROVEMENT", result
    assert result["best_id"] == "baseline"
    assert result["budget"]["calls"] == 1
    assert result["candidates"][0]["status"] == "MISMATCH"
    assert result["candidates"][0]["repairs"] == 0


def test_candidate_unknown_enters_repair_with_reference_and_trace(eda_case, tmp_path):
    cfg, kind = eda_case
    original = Path(cfg.sources[0]).read_text(encoding="utf-8")
    broken = tmp_path / "unknown.v"
    failed = original.replace("sel ? a + b : a - b", "8'hxx") if kind == "comb" else original.replace(
        "y <= a + b", "y <= 8'hxx")
    broken.write_text(failed, encoding="utf-8")
    cfg.llm.mock_responses[0] = str(broken)
    cfg.budget.max_candidates = 1
    run = RunContext(cfg).run()
    root = Path(run["run_dir"]) / "candidates/c001"
    before = json.loads((root / "r0/validation/validation.json").read_text())
    assert before["status"] == "CANDIDATE_UNKNOWN"
    assert before["counterexample"]["trace"][-1]["candidate"] == "xxxxxxxx"
    prompt = (root / "r1/prompt.txt").read_text(encoding="utf-8")
    assert "ORIGINAL REFERENCE RTL:\n" + original in prompt
    assert "FAILED CANDIDATE RTL:\n" + failed in prompt
    assert "COUNTEREXAMPLE" in prompt and "xxxxxxxx" in prompt
    after = run["candidates"][0]
    assert after["repairs"] == 1 and after["validation"]["status"] == "PASS"


def test_doctor_cli_exit_code(tmp_path, monkeypatch):
    from conftest import ROOT
    from rtl_opt import graph
    from rtl_opt.config import load_config
    from rtl_opt.storage import write_json

    cfg = load_config(ROOT / "configs/smoke_comb.json")
    cfg.output_dir = str(tmp_path / "runs")
    cfg_path = tmp_path / "cfg.json"
    write_json(cfg_path, cfg.public_dict())

    monkeypatch.setattr(
        graph, "doctor",
        lambda c, w, t=None: {
            "yosys": {"status": "OK"}, "yosys-abc": {"status": "OK"},
            "iverilog": {"status": "OK"}, "vvp": {"status": "OK"},
            "liberty": {"status": "OK"}, "model": {"status": "MOCK"},
        },
    )
    assert main(["doctor", "--config", str(cfg_path)]) == 0

    monkeypatch.setattr(
        graph, "doctor",
        lambda c, w, t=None: {
            "yosys": {"status": "TIMEOUT"}, "yosys-abc": {"status": "OK"},
            "iverilog": {"status": "OK"}, "vvp": {"status": "OK"},
            "liberty": {"status": "OK"}, "model": {"status": "MOCK"},
        },
    )
    assert main(["doctor", "--config", str(cfg_path)]) == 1


def test_attempt_history_included_in_subsequent_prompts(eda_case):
    cfg, _ = eda_case
    cfg.budget.max_candidates = 2
    result = RunContext(cfg).run()
    prompt_c2 = (Path(result["run_dir"]) / "candidates/c002/r0/prompt.txt").read_text(encoding="utf-8")
    assert "ATTEMPT HISTORY:" in prompt_c2 and "c001:" in prompt_c2
