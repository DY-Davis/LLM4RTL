"""Independent pre-layout setup check for flat, single-clock demo netlists."""
import json
import math
import re
import shutil
from pathlib import Path

from .critical_path import critical_path
from .models import PipelineError
from .storage import write_json
from .netlist import mapped_signature
from .runner import run_tool, ys_quote


def constraints(ports, clock, reset, period):
    if not math.isfinite(period) or period <= 0:
        raise ValueError("Invalid period")
    for name in (clock, reset):
        if name is not None and (not re.fullmatch(r"[A-Za-z_]\w*", name)
                                 or ports.get(name, {}).get("direction") != "input"
                                 or len(ports[name]["bits"]) != 1):
            raise ValueError("Expected a scalar clock/reset input")
    if reset and (not clock or reset == clock):
        raise ValueError("Invalid reset")
    source = f" [get_ports {clock}]" if clock else ""
    # Data inputs include buses. Iterate over port bits to skip the physical clock/reset.
    skip = " ".join(name for name in (clock, reset) if name)
    lines = [f"create_clock -name core -period {period}{source}",
             "foreach port [all_inputs] {",
             "  if {[lsearch -exact {" + skip + "} [get_name $port]] < 0} {",
             "    set_input_delay -clock core 0 $port",
             "    set_input_transition 0.02 $port",
             "  }", "}",
             "set_output_delay -clock core 0 [all_outputs]",
             "set_load 2.0 [all_outputs]"]
    if reset:
        lines.append(f"set_false_path -from [get_ports {reset}]")
    return "\n".join(lines)


def parse_setup(log, period):
    if re.search(r"(?im)^\s*(?:error|fatal|warning)\b|no paths found", log):
        raise ValueError("OpenSTA diagnostics require review")
    matches = re.findall(r"(?m)^\s*([+-]?\d+(?:\.\d+)?)\s+slack \((MET|VIOLATED)\)", log)
    if not matches:
        raise ValueError("No constrained setup slack")
    slack = min(float(value) for value, _ in matches)
    if not math.isfinite(slack) or any((float(v) < 0) != (label == "VIOLATED") for v, label in matches):
        raise ValueError("Inconsistent or unresolved setup slack")
    return {"slack_ns": slack, "met": slack >= 0,
            "required_period_ps": round((period - slack) * 1000, 3)}


def measure(mapped, expected, config, work, sta, period, timeout=lambda: 30):
    top = config["top"]
    lib = str(Path(config["liberty"]).resolve())
    if not re.fullmatch(r"[A-Za-z_]\w*", top) or any(ch in lib for ch in "{}\\\r\n"):
        raise ValueError("Unsupported top or library path")
    module = json.loads(mapped.read_text(encoding="utf8"))["modules"][top]
    if not expected or mapped_signature(module) != expected:
        raise ValueError("Mapped netlist signature mismatch")
    sdc = constraints(module["ports"], config["clock"], config["reset"], period)
    work.mkdir(parents=True, exist_ok=True)
    # Older Yosys readers cannot round-trip Unicode source paths in attributes.
    module["attributes"] = {}
    for item in [*module["cells"].values(), *module["netnames"].values()]:
        item["attributes"] = {}
    data = json.dumps({"modules": {top: module}}, ensure_ascii=False)
    (work / "flat.json").write_text(data, encoding="utf8")
    script = ("read_json flat.json\nwrite_verilog -noattr -noexpr mapped.v\ndesign -reset\n"
              + "read_liberty -lib " + ys_quote(lib) + "\nread_verilog mapped.v\n"
              + f"hierarchy -check -top {top}\nwrite_json check.json\n")
    (work / "export.ys").write_text(script, encoding="utf8")
    result = run_tool([config.get("yosys", "yosys"), "-s", "export.ys"], work, timeout(), "export")
    if result.status != "OK":
        raise ValueError("Netlist export " + result.status)
    exported = json.loads((work / "check.json").read_text(encoding="utf8"))["modules"][top]
    if mapped_signature(exported) != expected:
        raise ValueError("Connectivity changed during export")
    # OpenSTA 2.0 may misinterpret Unicode paths passed through Tcl.
    shutil.copyfile(lib, work / "cells.lib")
    tcl = (f"read_liberty cells.lib\nread_verilog mapped.v\nlink_design {top}\n"
           + sdc + "\nreport_checks -path_delay max -digits 6\n")
    (work / "setup.tcl").write_text(tcl, encoding="utf8")
    result = run_tool([sta, "-no_init", "-exit", "setup.tcl"], work, timeout(), "sta")
    if result.status != "OK":
        raise ValueError("OpenSTA " + result.status)
    log = result.stdout + "\n" + result.stderr
    setup = parse_setup(log, period)
    path = critical_path(log, exported)
    if path:
        setup["critical_path"] = path
    return setup


def setup_check(cfg, folder, metrics, timeout, baseline=None):
    """Independent measurement, relative to the original circuit, for a fresh mapping."""
    work = folder / "sta"
    try:
        result = measure(folder / "evaluation/mapped.json", metrics.netlist_id,
                         cfg.public_dict(), work, cfg.sta, cfg.sta_period_ns, timeout)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PipelineError("STA_ERROR", str(exc)) from exc
    reference = baseline if baseline is not None else result
    delta = round(result["required_period_ps"] - reference["required_period_ps"], 3)
    result.update(period_ns=cfg.sta_period_ns, delta_ps=delta,
                  status="STA_PASS" if result["met"] and delta <= 0 else "STA_RISK")
    write_json(work / "setup.json", result)
    return result
