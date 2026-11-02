import json
import math
import re
from urllib.parse import urlsplit
from dataclasses import asdict, dataclass, field
from pathlib import Path
from .models import PipelineError


@dataclass
class BudgetConfig:
    max_candidates: int = 8
    max_repairs: int = 1
    max_calls: int = 18
    max_tokens: int = 64000
    max_seconds: float = 600
    final_reserve_seconds: float = 60
    patience: int = 3
    max_cost: float | None = None


@dataclass
class ModelConfig:
    backend: str = "mock"
    base_url: str = "https://api.deepseek.com"
    model: str = ""
    api_key_env: str = "LLM4RTL_API_KEY"
    max_output_tokens: int = 4096
    timeout: float = 60
    max_retries: int = 1
    mock_responses: list[str] = field(default_factory=list)
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None
    price_date: str | None = None
    price_currency: str = "unspecified"


@dataclass
class RunConfig:
    sources: list[str]
    top: str
    liberty: str
    include_dirs: list[str] = field(default_factory=list)
    defines: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, int] = field(default_factory=dict)
    clock: str | None = None
    clock_edge: str = "posedge"
    reset: str | None = None
    reset_active: int = 1
    reset_cycles: int = 3
    steps: int = 64
    seed: int = 7
    testbench: str | None = None
    tb_module: str = "tb"
    yosys: str = "yosys"
    abc: str = "yosys-abc"
    iverilog: str = "iverilog"
    vvp: str = "vvp"
    tool_timeout: float = 30
    area_unit: str = "library_unit"
    output_dir: str = "runs"
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    llm: ModelConfig = field(default_factory=ModelConfig)

    def public_dict(self):
        return asdict(self)


def load_config(path: str | Path) -> RunConfig:
    path = Path(path).resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["budget"] = BudgetConfig(**data.get("budget", {}))
        data["llm"] = ModelConfig(**data.get("llm", {}))
        cfg = RunConfig(**data)
    except (OSError, ValueError, TypeError) as exc:
        raise PipelineError("CONFIG_ERROR", str(exc)) from exc
    for values in (cfg.sources, cfg.include_dirs, cfg.llm.mock_responses):
        if not isinstance(values, list) or any(not isinstance(p, str) for p in values):
            raise PipelineError("CONFIG_ERROR", "File lists must contain string paths")
    if not isinstance(cfg.parameters, dict) or not isinstance(cfg.defines, dict):
        raise PipelineError("CONFIG_ERROR", "parameters/defines must be objects")
    for value in (cfg.top, cfg.liberty, cfg.output_dir, cfg.yosys, cfg.abc, cfg.iverilog,
                  cfg.vvp, cfg.tb_module, cfg.llm.base_url, cfg.llm.model,
                  cfg.llm.api_key_env):
        if not isinstance(value, str):
            raise PipelineError("CONFIG_ERROR", "Expected string configuration field")
    integer_limits = [cfg.steps, cfg.reset_cycles, cfg.seed, cfg.reset_active,
                      cfg.budget.max_candidates, cfg.budget.max_repairs,
                      cfg.budget.max_calls, cfg.budget.max_tokens,
                      cfg.budget.patience, cfg.llm.max_retries, cfg.llm.max_output_tokens]
    if any(type(v) is not int for v in integer_limits):
        raise PipelineError("CONFIG_ERROR", "Counts and seeds must be integers")
    real_limits = [cfg.tool_timeout, cfg.budget.max_seconds,
                   cfg.budget.final_reserve_seconds, cfg.llm.timeout]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in real_limits):
        raise PipelineError("CONFIG_ERROR", "Timeouts must be finite numbers")
    if not cfg.sources or not re.fullmatch(r"[A-Za-z_]\w*", cfg.top):
        raise PipelineError("CONFIG_ERROR", "sources and a simple explicit top are required")
    for name in [cfg.clock, cfg.reset, cfg.tb_module, *cfg.parameters, *cfg.defines]:
        if name is not None and (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name)):
            raise PipelineError("CONFIG_ERROR", "Unsupported identifier")
    if any(type(v) is not int for v in cfg.parameters.values()):
        raise PipelineError("CONFIG_ERROR", "Only integer parameter overrides are supported")
    if any(not re.fullmatch(r"[-A-Za-z0-9_+'\".]+", str(v)) for v in cfg.defines.values()):
        raise PipelineError("CONFIG_ERROR", "Unsupported macro value")
    if cfg.clock_edge not in ("posedge", "negedge") or cfg.reset_active not in (0, 1):
        raise PipelineError("CONFIG_ERROR", "Invalid clock/reset contract")
    if cfg.steps < 8 or cfg.reset_cycles < 1:
        raise PipelineError("CONFIG_ERROR", "steps >= 8 and reset_cycles >= 1 required")
    b, m = cfg.budget, cfg.llm
    if any(v <= 0 for v in [cfg.tool_timeout, b.max_seconds, b.max_calls, b.max_tokens,
                            b.max_candidates, b.patience, m.max_output_tokens, m.timeout]):
        raise PipelineError("CONFIG_ERROR", "Limits must be positive")
    if b.max_repairs < 0 or m.max_retries < 0 or not 0 < b.final_reserve_seconds < b.max_seconds:
        raise PipelineError("CONFIG_ERROR", "Invalid repair, retry or final reserve limits")
    if m.backend not in ("mock", "deepseek"):
        raise PipelineError("CONFIG_ERROR", "backend must be mock or deepseek")
    if m.backend == "deepseek" and (not m.model or not m.base_url.startswith("https://")):
        raise PipelineError("CONFIG_ERROR", "Real backend needs explicit model and HTTPS endpoint")
    endpoint = urlsplit(m.base_url)
    if endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
        raise PipelineError("CONFIG_ERROR", "Model URL must not contain credentials/query/fragment")
    if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v) or v < 0)
           for v in [m.input_price_per_million, m.output_price_per_million, b.max_cost]):
        raise PipelineError("CONFIG_ERROR", "Prices must be finite and non-negative")
    if b.max_cost is not None and (m.input_price_per_million is None or
                                  m.output_price_per_million is None or not m.price_date):
        raise PipelineError("CONFIG_ERROR", "Cost cap requires explicit dated input/output prices")
    def resolve(p):
        return str((path.parent / p).resolve())
    cfg.sources = [resolve(p) for p in cfg.sources]
    cfg.include_dirs = [resolve(p) for p in cfg.include_dirs]
    cfg.liberty = resolve(cfg.liberty)
    cfg.output_dir = resolve(cfg.output_dir)
    if cfg.testbench:
        cfg.testbench = resolve(cfg.testbench)
    cfg.llm.mock_responses = [resolve(p) for p in cfg.llm.mock_responses]
    for p in [*cfg.sources, cfg.liberty, *cfg.include_dirs,
              *cfg.llm.mock_responses, *([cfg.testbench] if cfg.testbench else [])]:
        if not Path(p).exists():
            raise PipelineError("CONFIG_ERROR", f"Missing input: {p}")
    if not re.search(r"\bmodule\s+" + re.escape(cfg.top) + r"\b",
                     Path(cfg.sources[0]).read_text(encoding="utf-8")):
        raise PipelineError("CONFIG_ERROR", "First source must contain the editable top module")
    return cfg
