import json
import sys
import urllib.error
from pathlib import Path
import pytest
from rtl_opt.budget import Budget
from rtl_opt.config import BudgetConfig, ModelConfig, load_config
from rtl_opt.llm import ModelClient
from rtl_opt.models import PipelineError
from rtl_opt.runner import run_tool


def test_timeout_does_not_hang(tmp_path):
    r = run_tool([sys.executable, "-c", "import time; time.sleep(15)"],
                 tmp_path, 0.1, "timeout")
    assert r.status == "TIMEOUT" and r.seconds < 5


def test_unknown_usage_spends_reservation_and_call_limit(tmp_path):
    b = Budget(BudgetConfig(max_calls=1), tmp_path / "usage.jsonl")
    n = b.reserve("hello", 100)
    b.settle(n, {"status": "ERROR", "usage": None}, ModelConfig())
    assert b.tokens == n and b.summary()["token_budget_not_enforced"]
    with pytest.raises(PipelineError, match="invocation"):
        b.reserve("again", 100)


def test_transient_endpoint_retry_records_all_attempts(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM4RTL_API_KEY", "test-only")
    cfg = ModelConfig(backend="deepseek", model="test", max_retries=1)
    budget = Budget(BudgetConfig(), tmp_path / "usage.jsonl")
    attempts = []
    def fake(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise urllib.error.HTTPError("https://example", 429, "limited", {}, None)
        return {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3}}
    monkeypatch.setattr("rtl_opt.llm.request_completion", fake)
    monkeypatch.setattr("rtl_opt.llm.time.sleep", lambda _: None)
    assert ModelClient(cfg, budget).complete("prompt") == "ok"
    rows = [json.loads(l) for l in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert [r["status"] for r in rows] == ["ERROR", "OK"]
    assert budget.calls == 2 and budget.unknown_usage


def test_truncated_model_output_rejected_and_billed(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM4RTL_API_KEY", "test-only")
    cfg = ModelConfig(backend="deepseek", model="test")
    b = Budget(BudgetConfig(), tmp_path / "usage.jsonl")
    monkeypatch.setattr("rtl_opt.llm.request_completion", lambda *a:
        {"choices": [{"finish_reason": "length", "message": {"content": "module"}}],
         "usage": {"prompt_tokens": 5, "completion_tokens": 20}})
    with pytest.raises(PipelineError, match="finish_reason=length"):
        ModelClient(cfg, b).complete("p")
    assert b.tokens == 25
    assert json.loads((tmp_path / "usage.jsonl").read_text())["finish_reason"] == "length"


def test_output_requires_exactly_one_complete_fenced_reply():
    from rtl_opt.agent import extract_rtl

    source = "module top; endmodule"
    fence = chr(96) * 3
    reply = f"{fence}verilog\n{source}\n{fence}"
    assert extract_rtl(reply, "top").strip() == source
    for invalid in (f"Explanation\n{reply}", f"{reply}\n{reply}", f"{fence}verilog\n{source}"):
        with pytest.raises(PipelineError, match="only one complete Verilog file"):
            extract_rtl(invalid, "top")


def test_cost_limit_prevents_a_request(tmp_path):
    b = Budget(BudgetConfig(max_cost=0.00001), tmp_path / "usage.jsonl")
    model = ModelConfig(input_price_per_million=1, output_price_per_million=2,
                        price_date="2026-11-02")
    with pytest.raises(PipelineError, match="Cost"):
        b.reserve("a prompt", 100, model)
    assert b.calls == 0


def test_invalid_numeric_configuration_is_rejected(tmp_path):
    from conftest import ROOT
    data = json.loads((ROOT / "configs/smoke_comb.json").read_text())
    data["steps"] = 8.5
    config = tmp_path / "invalid.json"
    config.write_text(json.dumps(data))
    with pytest.raises(PipelineError, match="integers"):
        load_config(config)


def test_stop_reason_checks_cost_limit(tmp_path):
    from conftest import ROOT
    from rtl_opt.models import RunState
    from rtl_opt.search import stop_reason

    cfg = load_config(ROOT / "configs/smoke_comb.json")
    cfg.budget.max_cost = 0.05
    b = Budget(cfg.budget, tmp_path / "usage.jsonl")
    b.cost_accounted = 0.05
    assert stop_reason(RunState("r1"), cfg, b) == "COST_LIMIT"


def test_temperature_config_validation(tmp_path):
    from conftest import ROOT
    data = load_config(ROOT / "configs/smoke_comb.json").public_dict()
    data["llm"]["temperature"] = 0.4
    ok_cfg = tmp_path / "ok.json"
    ok_cfg.write_text(json.dumps(data))
    assert load_config(ok_cfg).llm.temperature == 0.4
    data["llm"]["temperature"] = 2.5
    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text(json.dumps(data))
    with pytest.raises(PipelineError, match="temperature"):
        load_config(bad_cfg)
