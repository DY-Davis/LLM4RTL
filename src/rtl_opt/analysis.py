import json
from collections import Counter
from pathlib import Path
from .models import DesignProfile, PipelineError
from .runner import run_tool, ys_quote


def load_script(cfg, sources):
    opts = ["-sv"]
    opts += ["-I" + ys_quote(p) for p in cfg.include_dirs]
    opts += ["-D" + k + "=" + str(v) for k, v in cfg.defines.items()]
    lines = ["read_verilog " + " ".join(opts + [ys_quote(p) for p in sources])]
    for name, value in cfg.parameters.items():
        lines.append(f"chparam -set {name} {value} {cfg.top}")
    return lines + [f"hierarchy -check -top {cfg.top}", "proc", "flatten", "opt"]


def analyze(cfg, sources, workdir, timeout=None):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    output = workdir / "design.json"
    script = "\n".join(load_script(cfg, sources) +
                       ["check -assert", "write_json " + ys_quote(output)])
    sf = workdir / "analysis.ys"
    sf.write_text(script, encoding="utf-8")
    result = run_tool([cfg.yosys, "-Q", "-T", "-s", sf], workdir,
                      timeout or cfg.tool_timeout, "analysis")
    if result.status != "OK" or not output.exists():
        raise PipelineError("TIMEOUT" if result.status == "TIMEOUT" else "RTL_ERROR",
                            (result.stderr or result.stdout)[-2000:])
    module = json.loads(output.read_text())["modules"][cfg.top]
    ports = {n: {"direction": p["direction"], "width": len(p["bits"]),
                 "signed": bool(p.get("signed", 0))}
             for n, p in module["ports"].items()}
    if any(p["direction"] == "inout" for p in ports.values()):
        raise PipelineError("UNSUPPORTED", "Bidirectional ports unsupported in v0.1")
    if any(not n.replace("_", "a").isalnum() or n[0].isdigit() for n in ports):
        raise PipelineError("UNSUPPORTED", "Escaped port names unsupported")
    if set(ports) & {"__sample", "__done"}:
        raise PipelineError("UNSUPPORTED", "Ports collide with reserved TB markers")
    cells = module.get("cells", {})
    counts = dict(Counter(c["type"] for c in cells.values()))
    if any("latch" in t.lower() for t in counts):
        raise PipelineError("UNSUPPORTED", "Latch-based designs unsupported")
    sequential = any("dff" in t.lower() or "mem" in t.lower() for t in counts)
    if cfg.clock:
        if cfg.clock not in ports or ports[cfg.clock]["direction"] != "input" or ports[cfg.clock]["width"] != 1:
            raise PipelineError("CONFIG_ERROR", "Clock must be a one-bit input")
        clock_bits = module["ports"][cfg.clock]["bits"]
        for cell in cells.values():
            parameters = cell.get("parameters", {})
            for pin in ("CLK", "RD_CLK", "WR_CLK"):
                enabled = parameters.get(pin + "_ENABLE")
                polarity = parameters.get(pin + "_POLARITY")
                for index, bit in enumerate(cell.get("connections", {}).get(pin, [])):
                    if enabled is not None and not (int(enabled, 2) >> index & 1):
                        continue
                    if isinstance(bit, int) and bit not in clock_bits:
                        raise PipelineError("UNSUPPORTED", "Multiple/derived clocks unsupported")
                    if polarity is not None and (int(polarity, 2) >> index & 1) != (
                            cfg.clock_edge == "posedge"):
                        raise PipelineError("CONFIG_ERROR", "Clock edge conflicts with RTL")
    elif sequential:
        raise PipelineError("NEEDS_CONFIG", "Sequential design needs explicit clock contract")
    if cfg.reset and (cfg.reset not in ports or ports[cfg.reset]["width"] != 1 or
                      ports[cfg.reset]["direction"] != "input"):
        raise PipelineError("CONFIG_ERROR", "Reset must be a one-bit input")
    if cfg.reset:
        reset_bits = module["ports"][cfg.reset]["bits"]
        for cell in cells.values():
            for pin in ("ARST", "SRST"):
                if cell.get("connections", {}).get(pin) == reset_bits:
                    polarity = cell.get("parameters", {}).get(pin + "_POLARITY")
                    if polarity is not None and int(polarity, 2) != cfg.reset_active:
                        raise PipelineError("CONFIG_ERROR", "Reset polarity conflicts with RTL")
    if cfg.reset == cfg.clock and cfg.reset:
        raise PipelineError("CONFIG_ERROR", "Clock and reset must differ")
    if sequential and not cfg.reset and not cfg.testbench:
        raise PipelineError("NEEDS_CONFIG", "Sequential auto stimulus needs explicit reset")
    return DesignProfile(cfg.top, ports, sequential, counts)
