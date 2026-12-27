import re
from dataclasses import asdict, replace
from pathlib import Path
from .analysis import analyze
from .evaluation import evaluate
from .models import PipelineError
from .storage import write_json
from .verification import validate, simulate, compare_samples


def make_mutant(cfg, profile, workdir, *, invert=True):
    """Invert one real output through a wrapper; preserve parameter specialization."""
    name = cfg.top + "__reference"
    text = Path(cfg.sources[0]).read_text(encoding="utf-8")
    text = re.sub(r"(\bmodule\s+)" + re.escape(cfg.top) + r"\b",
                  lambda m: m.group(1) + name, text, count=1)
    ports = profile.ports
    outs = [n for n, p in ports.items() if p["direction"] == "output"]
    if not outs:
        raise PipelineError("BASELINE_ERROR", "No observable output for mutation self-check")
    lines = [text, f"module {cfg.top}(" + ", ".join(ports) + ");"]
    for n, p in ports.items():
        lines.append(f"{p['direction']} {'signed ' if p['signed'] else ''}[{p['width']-1}:0] {n};")
        if p["direction"] == "output":
            lines.append(f"wire [{p['width']-1}:0] original_{n};")
            operator = "~" if invert and n == outs[0] else ""
            lines.append(f"assign {n} = {operator}original_{n};")
    params = "#(" + ", ".join(f".{n}({v})" for n, v in cfg.parameters.items()) + ")" if cfg.parameters else ""
    lines.append(f"{name} {params} original (" +
                 ", ".join(f".{n}({'original_'+n if p['direction']=='output' else n})"
                           for n, p in ports.items()) + ");")
    lines.append("endmodule")
    path = Path(workdir) / ("mutant.v" if invert else "equivalent.v")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_baseline(cfg, workdir, timeout):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    profile = analyze(cfg, cfg.sources, workdir / "analysis", timeout())
    write_json(workdir / "profile.json", profile)
    validation = validate(cfg, profile, cfg.sources, workdir / "self", timeout)
    if validation.status != "PASS":
        raise PipelineError("BASELINE_ERROR", "Original self-check failed: " + validation.message)
    mutant = make_mutant(cfg, profile, workdir)
    gold = simulate(cfg, profile, cfg.sources, workdir / "mutation-gold", timeout)
    # Wrapper is already specialized, so TB must not override its parameters.
    mcfg = replace(cfg, parameters={})
    mutated = simulate(mcfg, profile, [str(mutant), *cfg.sources[1:]],
                       workdir / "mutation-opt", timeout)
    mutation = compare_samples(profile, gold, mutated)
    write_json(workdir / "mutation-check.json", mutation)
    if mutation.status != "MISMATCH":
        raise PipelineError("BASELINE_ERROR", "Output mutation was not rejected")
    metrics = evaluate(cfg, cfg.sources, workdir / "evaluation", timeout)
    record = {"profile": asdict(profile), "validation": asdict(validation),
              "mutation_status": mutation.status, "metrics": asdict(metrics)}
    write_json(workdir / "baseline.json", record)
    return profile, metrics, validation
