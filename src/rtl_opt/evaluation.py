import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from .analysis import load_script
from .netlist import mapped_signature
from .models import Metrics, PipelineError
from .runner import run_tool, ys_quote
from .storage import digest, file_hash, write_json

EVALUATOR_VERSION = "mapped_area_depth_v2_nldm_register_cut"

_LIBERTY_CACHE: dict[tuple[str, int, int], dict] = {}
_VERSION_CACHE: dict[tuple[str, tuple[str, ...]], str] = {}


def _time_scale_ps(text: str) -> float | None:
    match = re.search(r'\btime_unit\s*:\s*"?\s*([0-9.]+)\s*(ns|ps|us|fs)\s*"?\s*;', text)
    if not match:
        return None
    value, unit = float(match.group(1)), match.group(2)
    scale = {"us": 1e6, "ns": 1e3, "ps": 1.0, "fs": 1e-3}[unit]
    return value * scale


def _parse_lut_1d_load(block: str) -> tuple[list[float], list[float]] | None:
    idx2 = re.search(r'index_2\s*\(\s*"([^"]+)"\s*\)', block)
    vals = re.search(r'values\s*\((.*?)\)\s*;', block, re.S)
    if not idx2 or not vals:
        return None
    loads = [float(x) for x in idx2.group(1).split(",") if x.strip()]
    rows = re.findall(r'"([^"]+)"', vals.group(1))
    if not loads or not rows:
        return None
    # Use the middle slew row as a consistent nominal transition operating point.
    mid_row = [float(x) for x in rows[len(rows) // 2].split(",") if x.strip()]
    if len(mid_row) != len(loads):
        return None
    return loads, mid_row


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    if len(xs) == 1 or x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        # Linear extrapolation for high fanout beyond table max load.
        slope = (ys[-1] - ys[-2]) / max(xs[-1] - xs[-2], 1e-9)
        return ys[-1] + slope * (x - xs[-1])
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            ratio = (x - xs[i]) / max(xs[i + 1] - xs[i], 1e-9)
            return ys[i] + ratio * (ys[i + 1] - ys[i])
    return ys[-1]


def parse_liberty(path: str | Path) -> dict:
    resolved = Path(path).resolve()
    stat = resolved.stat()
    key = (str(resolved), stat.st_mtime_ns, stat.st_size)
    if key in _LIBERTY_CACHE:
        return _LIBERTY_CACHE[key]
    text = resolved.read_text(encoding="utf-8")
    scale_ps = _time_scale_ps(text)
    areas: dict[str, float] = {}
    sequential: set[str] = set()
    pin_caps: dict[str, dict[str, float]] = {}
    arcs: dict[str, dict[tuple[str, str], tuple[list[float], list[float]]]] = {}

    matches = list(re.finditer(r'\bcell\s*\(\s*"?([^")\s]+)"?\s*\)\s*\{', text))
    for index, match in enumerate(matches):
        name = match.group(1)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end():end]
        area = re.search(r"\barea\s*:\s*([+\-0-9.eE]+)\s*;", body)
        if area:
            value = float(area.group(1))
            if math.isfinite(value) and value >= 0:
                areas[name] = value
        if re.search(r"\b(?:ff|latch)\s*\(", body):
            sequential.add(name)

        cell_caps: dict[str, float] = {}
        cell_arcs: dict[tuple[str, str], tuple[list[float], list[float]]] = {}
        pin_matches = list(re.finditer(r'\bpin\s*\(\s*"?([^")\s]+)"?\s*\)\s*\{', body))
        for p_idx, p_match in enumerate(pin_matches):
            pin_name = p_match.group(1)
            p_end = pin_matches[p_idx + 1].start() if p_idx + 1 < len(pin_matches) else len(body)
            p_body = body[p_match.end():p_end]
            cap_m = re.search(r"\bcapacitance\s*:\s*([+\-0-9.eE]+)\s*;", p_body)
            if cap_m:
                cell_caps[pin_name] = float(cap_m.group(1))
            if re.search(r"\bdirection\s*:\s*output\s*;", p_body):
                timing_matches = list(re.finditer(r"\btiming\s*\(\s*\)\s*\{", p_body))
                for t_idx, t_match in enumerate(timing_matches):
                    t_end = timing_matches[t_idx + 1].start() if t_idx + 1 < len(timing_matches) else len(p_body)
                    t_body = p_body[t_match.end():t_end]
                    rel_m = re.search(r'\brelated_pin\s*:\s*"([^"]+)"\s*;', t_body)
                    if not rel_m:
                        continue
                    rel_pin = rel_m.group(1).strip()
                    tables = []
                    for kind in ("cell_rise", "cell_fall"):
                        k_m = re.search(rf"\b{kind}\s*\([^)]*\)\s*\{{(.*?)\}}", t_body, re.S)
                        if k_m:
                            parsed = _parse_lut_1d_load(k_m.group(1))
                            if parsed:
                                tables.append(parsed)
                    if len(tables) != 2 or scale_ps is None or tables[0][0] != tables[1][0]:
                        continue
                    loads = tables[0][0]
                    worst_ps = [
                        max(t[1][i] for t in tables if len(t[1]) == len(loads)) * scale_ps
                        for i in range(len(loads))
                    ]
                    arc_key = (rel_pin, pin_name)
                    if arc_key not in cell_arcs or worst_ps[-1] > cell_arcs[arc_key][1][-1]:
                        cell_arcs[arc_key] = (loads, worst_ps)
        if cell_caps:
            pin_caps[name] = cell_caps
        if cell_arcs:
            arcs[name] = cell_arcs

    if not areas:
        raise PipelineError("METRIC_ERROR", "No valid Liberty cell areas")
    info = {
        "areas": areas,
        "sequential": sequential,
        "pin_caps": pin_caps,
        "arcs": arcs,
        "time_scale_ps": scale_ps,
    }
    _LIBERTY_CACHE[key] = info
    return info


def sequential_types(path):
    return set(parse_liberty(path)["sequential"])


def library_areas(path):
    return dict(parse_liberty(path)["areas"])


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


def mapped_timing_ps(module, liberty_info) -> float | None:
    """Register-cut pre-layout NLDM combinational path delay estimate in ps (not full STA)."""
    arcs = liberty_info.get("arcs", {})
    if not arcs:
        return None
    sequential = liberty_info["sequential"]
    pin_caps = liberty_info.get("pin_caps", {})

    # Estimate capacitive load per net bit from sink cell input pin capacitances.
    net_load: dict = defaultdict(float)
    for port in module.get("ports", {}).values():
        if port["direction"] == "output":
            for bit in port["bits"]:
                net_load[bit] += 2.0  # nominal primary output load (fF)
    for cell in module.get("cells", {}).values():
        directions = cell.get("port_directions", {})
        c_caps = pin_caps.get(cell["type"], {})
        for pin_name, bits in cell.get("connections", {}).items():
            if directions.get(pin_name) == "input":
                cap = c_caps.get(pin_name, 1.0)
                for bit in bits:
                    net_load[bit] += cap

    arrival: dict = {"0": 0.0, "1": 0.0}
    for port in module.get("ports", {}).values():
        if port["direction"] == "input":
            arrival.update({bit: 0.0 for bit in port["bits"]})

    pending = []
    for cell in module.get("cells", {}).values():
        directions = cell.get("port_directions", {})
        if cell["type"] in sequential:
            for pin_name, bits in cell["connections"].items():
                if directions.get(pin_name) == "output":
                    arrival.update({bit: 0.0 for bit in bits})
        else:
            in_pins = [(pin_name, bits) for pin_name, bits in cell["connections"].items()
                       if directions.get(pin_name) == "input"]
            out_pins = [(pin_name, bits) for pin_name, bits in cell["connections"].items()
                        if directions.get(pin_name) == "output"]
            pending.append((cell["type"], in_pins, out_pins))

    while pending:
        deferred = []
        for ctype, in_pins, out_pins in pending:
            if all(bit in arrival for _, bits in in_pins for bit in bits):
                c_arcs = arcs.get(ctype, {})
                for out_name, out_bits in out_pins:
                    for out_bit in out_bits:
                        load = net_load.get(out_bit, 1.0)
                        best_arr = 0.0
                        for in_name, in_bits in in_pins:
                            in_arr = max((arrival[b] for b in in_bits), default=0.0)
                            lut = c_arcs.get((in_name, out_name))
                            if lut is None:
                                return None
                            gate_ps = _interp(lut[0], lut[1], load)
                            if not math.isfinite(gate_ps):
                                return None
                            best_arr = max(best_arr, in_arr + gate_ps)
                        arrival[out_bit] = best_arr
            else:
                deferred.append((ctype, in_pins, out_pins))
        if len(deferred) == len(pending):
            return None
        pending = deferred
    return round(max(arrival.values(), default=0.0), 2)


def mapped_breakdown(module, areas, sequential):
    seq_area = comb_area = 0.0
    seq_cells = 0
    counts = Counter()
    area_by_type = defaultdict(float)
    for cell in module.get("cells", {}).values():
        ctype = cell["type"]
        area = areas[ctype]
        counts[ctype] += 1
        area_by_type[ctype] += area
        if ctype in sequential:
            seq_area += area
            seq_cells += 1
        else:
            comb_area += area
    top_types = sorted(area_by_type, key=lambda k: area_by_type[k], reverse=True)[:5]
    top_cells = {ctype: counts[ctype] for ctype in top_types}
    return round(seq_area, 3), round(comb_area, 3), seq_cells, top_cells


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


def _tool_version(tool, args, workdir, timeout, label):
    key = (tool, tuple(args))
    if key not in _VERSION_CACHE:
        _VERSION_CACHE[key] = run_tool([tool, *args], workdir, timeout(), label).stdout
    return _VERSION_CACHE[key]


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
                           _tool_version(cfg.yosys, ["-V"], workdir, timeout, "yosys-version"),
                           _tool_version(cfg.abc, ["-c", "version"], workdir, timeout, "abc-version")])
    netlist = json.loads(output.read_text(encoding="utf-8"))
    liberty_info = parse_liberty(cfg.liberty)
    metrics = metrics_from_netlist(netlist, cfg.top, liberty_info["areas"], result.stdout,
                                   cfg.area_unit, evaluator_id)
    module = netlist["modules"][cfg.top]
    metrics.depth = mapped_depth(module, liberty_info["sequential"])
    seq_area, comb_area, seq_cells, top_cells = mapped_breakdown(
        module, liberty_info["areas"], liberty_info["sequential"])
    metrics.seq_area = seq_area
    metrics.comb_area = comb_area
    metrics.seq_cells = seq_cells
    metrics.top_cells = top_cells
    metrics.est_delay_ps = mapped_timing_ps(module, liberty_info)
    metrics.netlist_id = mapped_signature(module)
    write_json(workdir / "metrics.json", metrics)
    return metrics
