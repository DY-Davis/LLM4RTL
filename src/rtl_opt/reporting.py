from pathlib import Path
from .storage import write_json


def report(workdir, summary):
    workdir = Path(workdir)
    write_json(workdir / "summary.json", summary)
    baseline, final = summary.get("baseline_metrics") or {}, summary.get("final_metrics") or {}
    lines = ["# LLM4RTL Run", "", f"Status: **{summary['status']}**",
             f"Execution mode: **{summary['mode']}**", "",
             "Finite simulation evidence only. Logic depth is not time delay.",
             "No official quality score is calculated.", "",
             "| Metric | Baseline | Final |", "|---|---:|---:|"]
    for key in ("area", "depth", "cells"):
        lines.append(f"| {key} | {baseline.get(key, '—')} | {final.get(key, '—')} |")
    lines += ["", "Area unit: " + str(baseline.get("area_unit", "unknown")),
              "", "Validation: " + str(summary.get("validation_level", "INCONCLUSIVE")),
              "", "Stop reason: " + summary.get("stop_reason", ""),
              "", "Budget accounting:", "", chr(96)*3 + "json"]
    import json
    lines += [json.dumps(summary.get("budget", {}), indent=2), chr(96)*3, "",
              "## Candidates", "", "| ID | Status | Repairs |",
              "|---|---|---:|"]
    for item in summary.get("candidates", []):
        lines.append(f"| {item['id']} | {item['status']} | {item['repairs']} |")
    if summary.get("error"):
        lines += ["", "Error: " + summary["error"].replace("\n", " ")[:2000]]
    (workdir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
