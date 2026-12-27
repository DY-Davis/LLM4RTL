"""Bounded, diagnostic-only feedback from the worst OpenSTA maximum path."""
import re
from collections import Counter

_POINT = re.compile(r"^(Startpoint|Endpoint):\s+([A-Za-z0-9_.$\[\]/-]{1,100})\s", re.M)
_STAGE = re.compile(
    r"^[ \t]*([+-]?\d+(?:\.\d+)?)\s+[+-]?\d+(?:\.\d+)?\s+[\^v]\s+"
    r"([A-Za-z0-9_.$\[\]-]+)/(\w+)\s+\((\w+)\)", re.M)
_SLACK = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s+slack \((?:MET|VIOLATED)\)", re.M)


def critical_path(log, module):
    """Use exported cell names, not original RTL identifiers. Never guess a path."""
    blocks = re.split(r"(?m)(?=^Startpoint:)", log)
    ranked = []
    for block in blocks:
        match = _SLACK.search(block)
        if match:
            ranked.append((float(match[1]), block))
    if not ranked:
        return None
    _, block = min(ranked, key=lambda row: row[0])
    points = dict(_POINT.findall(block))
    if len(points) != 2 or "data arrival time" not in block:
        return None
    cells = module["cells"]
    sinks = Counter(bit for cell in cells.values() for pin, bits in cell["connections"].items()
                    if cell["port_directions"].get(pin) == "input" for bit in bits)
    stages = []
    for delay, inst, pin, kind in _STAGE.findall(block.split("data arrival time")[0]):
        cell = cells.get(inst)
        if not cell or cell["type"] != kind or cell["port_directions"].get(pin) != "output":
            continue
        bits = cell["connections"][pin]
        if len(bits) != 1:
            continue
        stages.append({"instance": inst, "cell": kind, "pin": pin,
                       "delay_ps": round(float(delay) * 1000, 3), "sink_pins": sinks[bits[0]]})
    if not stages:
        return None
    return {"start": points["Startpoint"], "end": points["Endpoint"],
            "stages": len(stages), "slowest": max(stages, key=lambda s: s["delay_ps"]),
            "most_loaded": max(stages, key=lambda s: s["sink_pins"])}


def path_hint(setup):
    path = (setup or {}).get("critical_path")
    if not path:
        return ""
    slow = path["slowest"]
    load = path["most_loaded"]
    advice = ("Reduce control fanout and evaluate independent low bits in parallel."
              if load["sink_pins"] >= 12 else
              "Shorten serial carry, compare or selection logic feeding the endpoint.")
    return (f"OpenSTA {path['start']} -> {path['end']}, {path['stages']} mapped stages, "
            f"largest delay {slow['cell']} {slow['delay_ps']} ps, "
            f"peak fanout {load['cell']} {load['sink_pins']} cell input pins. {advice}")
