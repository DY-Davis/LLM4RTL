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
    adaptive: bool = False


@dataclass
class ModelConfig:
    backend: str = "mock"
    base_url: str = "https://api.deepseek.com"
    model: str = ""
    api_key_env: str = "LLM4RTL_API_KEY"
    max_output_tokens: int = 4096
    timeout: float = 60
    max_retries: int = 1
    thinking: str | None = None
    temperature: float | None = None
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
    parameter_checks: list[dict[str, int]] = field(default_factory=list)
    clock: str | None = None
    clock_edge: str = "posedge"
    reset: str | None = None
    reset_active: int = 1
    reset_cycles: int = 3
    steps: int = 64
    seed: int = 7
    testbench: str | None = None
    protocol_testbench: str | None = None
    protocol_steps: int = 8
    formal_input_values: dict[str, list[int]] = field(default_factory=dict)
    tb_module: str = "tb"
    output_valid_markers: dict[str, str] = field(default_factory=dict)
    yosys: str = "yosys"
    abc: str = "yosys-abc"
    iverilog: str = "iverilog"
    vvp: str = "vvp"
    max_delay_ps: float | None = None
    sta: str | None = None
    sta_period_ns: float = 10.0
    use_strategy: bool = True
    structural_candidates: int = 0
    tool_timeout: float = 30
    formal_timeout: float | None = None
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
    if not isinstance(cfg.parameter_checks, list) or any(
            not isinstance(check, dict) or not check or any(
                not isinstance(k, str) or not re.fullmatch(r"[A-Za-z_]\w*", k) or type(v) is not int
                for k, v in check.items()) for check in cfg.parameter_checks):
        raise PipelineError("CONFIG_ERROR", "parameter_checks must contain integer override objects")
    if cfg.parameter_checks and (cfg.output_valid_markers or cfg.formal_input_values):
        raise PipelineError("CONFIG_ERROR", "Parameter sweeps require unmasked automatic stimulus")
    if (not isinstance(cfg.output_valid_markers, dict)
            or any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name)
                   or not isinstance(marker, str) or not re.fullmatch(r"[A-Za-z_]\w*", marker)
                   or marker in ("__sample", "__done")
                   for name, marker in cfg.output_valid_markers.items())
            or (cfg.output_valid_markers and not cfg.testbench)):
        raise PipelineError("CONFIG_ERROR", "Output validity markers require an external testbench")
    for value in (cfg.top, cfg.liberty, cfg.output_dir, cfg.yosys, cfg.abc, cfg.iverilog,
                  cfg.vvp, cfg.tb_module, cfg.llm.base_url, cfg.llm.model,
                  cfg.llm.api_key_env):
        if not isinstance(value, str):
            raise PipelineError("CONFIG_ERROR", "Expected string configuration field")
    if cfg.protocol_testbench is not None and (not isinstance(cfg.protocol_testbench, str)
            or not cfg.protocol_testbench or not cfg.clock):
        raise PipelineError("CONFIG_ERROR", "A protocol testbench needs a clock and a file")
    if (type(cfg.protocol_steps) is not int or cfg.protocol_steps < 8
            or not isinstance(cfg.formal_input_values, dict) or len(cfg.formal_input_values) > 1
            or (cfg.formal_input_values and cfg.clock)):
        raise PipelineError("CONFIG_ERROR", "Invalid protocol length or formal domain")
    for name, values in cfg.formal_input_values.items():
        if (not re.fullmatch(r"[A-Za-z_]\w*", name) or not isinstance(values, list)
                or not values or any(type(v) is not int or v < 0 for v in values)):
            raise PipelineError("CONFIG_ERROR", "Expected an input name and nonnegative integer values")
    integer_limits = [cfg.steps, cfg.reset_cycles, cfg.seed, cfg.reset_active,
                      cfg.budget.max_candidates, cfg.budget.max_repairs,
                      cfg.budget.max_calls, cfg.budget.max_tokens,
                      cfg.budget.patience, cfg.llm.max_retries, cfg.llm.max_output_tokens]
    if any(type(v) is not int for v in integer_limits):
        raise PipelineError("CONFIG_ERROR", "Counts and seeds must be integers")
    if type(cfg.budget.adaptive) is not bool:
        raise PipelineError("CONFIG_ERROR", "budget.adaptive must be boolean")
    if type(cfg.structural_candidates) is not int or not 0 <= cfg.structural_candidates <= 8:
        raise PipelineError("CONFIG_ERROR", "structural_candidates must be an integer from 0 through 8")
    if type(cfg.use_strategy) is not bool:
        raise PipelineError("CONFIG_ERROR", "use_strategy must be boolean")
    if cfg.max_delay_ps is not None and (type(cfg.max_delay_ps) not in (float, int)
            or not math.isfinite(cfg.max_delay_ps) or cfg.max_delay_ps <= 0):
        raise PipelineError("CONFIG_ERROR", "max_delay_ps must be finite and positive")
    if cfg.sta is not None and (not isinstance(cfg.sta, str) or not cfg.sta.strip()
                                or cfg.clock_edge != "posedge"):
        raise PipelineError("CONFIG_ERROR", "OpenSTA requires an executable and rising-edge or virtual clock")
    if (type(cfg.sta_period_ns) not in (int, float) or not math.isfinite(cfg.sta_period_ns)
            or cfg.sta_period_ns <= 0):
        raise PipelineError("CONFIG_ERROR", "sta_period_ns must be positive and finite")
    if cfg.formal_timeout is not None and (type(cfg.formal_timeout) not in (int, float)
            or not math.isfinite(cfg.formal_timeout) or cfg.formal_timeout <= 0):
        raise PipelineError("CONFIG_ERROR", "formal_timeout must be finite and positive")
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
    if m.thinking not in (None, "enabled", "disabled"):
        raise PipelineError("CONFIG_ERROR", "thinking must be enabled, disabled or omitted")
    if m.temperature is not None and (
            type(m.temperature) not in (int, float) or not math.isfinite(m.temperature)
            or not 0 <= m.temperature <= 2):
        raise PipelineError("CONFIG_ERROR", "temperature must be a finite number in [0, 2]")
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
    if cfg.sta and "/" in cfg.sta:
        cfg.sta = resolve(Path(cfg.sta).expanduser())
    cfg.liberty = resolve(cfg.liberty)
    cfg.output_dir = resolve(cfg.output_dir)
    if cfg.testbench:
        cfg.testbench = resolve(cfg.testbench)
    if cfg.protocol_testbench:
        cfg.protocol_testbench = resolve(cfg.protocol_testbench)
        if not Path(cfg.protocol_testbench).is_file():
            raise PipelineError("CONFIG_ERROR", "Missing protocol testbench")
    cfg.llm.mock_responses = [resolve(p) for p in cfg.llm.mock_responses]
    for p in [*cfg.sources, cfg.liberty, *cfg.include_dirs,
              *cfg.llm.mock_responses, *([cfg.testbench] if cfg.testbench else [])]:
        if not Path(p).exists():
            raise PipelineError("CONFIG_ERROR", f"Missing input: {p}")
    if not re.search(r"\bmodule\s+" + re.escape(cfg.top) + r"\b",
                     Path(cfg.sources[0]).read_text(encoding="utf-8")):
        raise PipelineError("CONFIG_ERROR", "First source must contain the editable top module")
    return cfg
