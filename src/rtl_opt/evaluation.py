import json
import math
import re
from pathlib import Path
from .analysis import load_script
from .models import Metrics, PipelineError
from .runner import run_tool, ys_quote
from .storage import digest, file_hash, write_json

EVALUATOR_VERSION = "mapped_area_depth_v1_register_cut"


def sequential_types(path):
    text = Path(path).read_text(encoding="utf-8")
    matches = list(re.finditer(r'\bcell\s*\(\s*"?([^")\s]+)"?\s*\)\s*\{', text))
    result = set()
    for index, match in enumerate(matches):
        end = matches[index+1].start() if index+1 < len(matches) else len(text)
        if re.search(r"\b(?:ff|latch)\s*\(", text[match.end():end]):
            result.add(match.group(1))
    return result


def mapped_depth(module, sequential):
    """Unit cell-depth proxy, cutting Liberty sequential cells at their outputs."""
    depths = {"0": 0, "1": 0}
    for port in module["ports"].values():
        if port["direction"] == "input":
            depths.update({bit: 0 for bit in port["bits"]})
    pending = []
    for cell in module.get("cells", {}).values():
        directions = cell.get("port_directions", {})
        if set(directions) != set(cell["connections"]):
            raise PipelineError("METRIC_ERROR", "Missing mapped pin directions")
        outputs = [bit for name, bits in cell["connections"].items()
                   if directions[name] == "output" for bit in bits]
        inputs = [bit for name, bits in cell["connections"].items()
                  if directions[name] == "input" for bit in bits]
        if cell["type"] in sequential:
            depths.update({bit: 0 for bit in outputs})
        else:
            pending.append((inputs, outputs))
    while pending:
        deferred = []
        for inputs, outputs in pending:
            if all(bit in depths for bit in inputs):
                depth = 1 + max((depths[bit] for bit in inputs), default=0)
                depths.update({bit: depth for bit in outputs})
            else:
                deferred.append((inputs, outputs))
        if len(deferred) == len(pending):
            raise PipelineError("METRIC_ERROR", "Unresolved drivers or combinational cycle")
        pending = deferred
    return max(depths.values(), default=0)


def library_areas(path):
    text = Path(path).read_text(encoding="utf-8")
    areas = {}
    matches = list(re.finditer(r'\bcell\s*\(\s*"?([^")\s]+)"?\s*\)\s*\{', text))
    for index, match in enumerate(matches):
        end = matches[index+1].start() if index+1 < len(matches) else len(text)
        area = re.search(r"\barea\s*:\s*([+\-0-9.eE]+)\s*;", text[match.end():end])
        if area:
            value = float(area.group(1))
            if math.isfinite(value) and value >= 0:
                areas[match.group(1)] = value
    if not areas:
        raise PipelineError("METRIC_ERROR", "No valid Liberty cell areas")
    return areas


def metrics_from_netlist(netlist, top, areas, log, unit, evaluator_id):
    cells = list(netlist["modules"][top].get("cells", {}).values())
    unknown = sorted({c["type"] for c in cells if c["type"] not in areas})
    if unknown:
        raise PipelineError("METRIC_ERROR", "Unmapped/unknown area cells: " + ", ".join(unknown))
    if not cells:
        raise PipelineError("METRIC_ERROR", "Empty mapped netlist; no area evidence")
    matches = re.findall(r"length=(\d+)", log)
    if not matches:
        raise PipelineError("METRIC_ERROR", "Missing longest-topological-path metric")
    area = sum(areas[c["type"]] for c in cells)
    if not math.isfinite(area) or area <= 0:
        raise PipelineError("METRIC_ERROR", "Nonpositive/invalid mapped area")
    return Metrics(area, int(matches[-1]), unit, evaluator_id, len(cells))


def evaluate(cfg, sources, workdir, timeout):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    output = workdir / "mapped.json"
    script = load_script(cfg, sources) + [
        "synth -top " + cfg.top + " -noabc",
        "dfflibmap -liberty " + ys_quote(cfg.liberty),
        "abc -exe " + ys_quote(cfg.abc) + " -liberty " + ys_quote(cfg.liberty),
        "clean", "read_liberty -lib " + ys_quote(cfg.liberty),
        "check -assert", "write_json " + ys_quote(output),
        "stat -liberty " + ys_quote(cfg.liberty), "ltp -noff"]
    sf = workdir / "synthesis.ys"
    sf.write_text("\n".join(script), encoding="utf-8")
    result = run_tool([cfg.yosys, "-Q", "-T", "-s", sf], workdir, timeout(), "synthesis")
    if result.status != "OK" or not output.exists():
        raise PipelineError("TIMEOUT" if result.status == "TIMEOUT" else "SYNTHESIS_ERROR",
                            (result.stderr or result.stdout)[-2000:])
    evaluator_id = digest([EVALUATOR_VERSION, file_hash(cfg.liberty),
                           cfg.area_unit, cfg.parameters, cfg.defines,
                           run_tool([cfg.yosys, "-V"], workdir, timeout(), "yosys-version").stdout,
                           run_tool([cfg.abc, "-c", "version"], workdir, timeout(), "abc-version").stdout])
    metrics = metrics_from_netlist(json.loads(output.read_text()), cfg.top,
                                   library_areas(cfg.liberty), result.stdout,
                                   cfg.area_unit, evaluator_id)
    metrics.depth = mapped_depth(json.loads(output.read_text())["modules"][cfg.top],
                                 sequential_types(cfg.liberty))
    write_json(workdir / "metrics.json", metrics)
    return metrics
