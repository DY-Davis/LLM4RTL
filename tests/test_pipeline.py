import json
from dataclasses import replace
from pathlib import Path
from rtl_opt.cli import main
from rtl_opt.graph import RunContext


def test_repair_and_final_recheck(eda_case):
    cfg, kind = eda_case
    cfg.budget.max_candidates = 2
    result = RunContext(cfg).run()
    assert result["status"] in ("IMPROVED", "NO_IMPROVEMENT"), result
    assert result["mode"] == "MOCK"
    assert result["validation_level"] == "SIM_PASS"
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
    assert results[1]["validation_level"] == "SIM_PASS"


def test_call_limit_prevents_repair_and_preserves_original(eda_case):
    cfg, _ = eda_case
    cfg.budget.max_calls = 1
    result = RunContext(cfg).run()
    assert result["status"] == "NO_IMPROVEMENT", result
    assert result["best_id"] == "baseline"
    assert result["budget"]["calls"] == 1
    assert result["candidates"][0]["status"] == "MISMATCH"
    assert result["candidates"][0]["repairs"] == 0
