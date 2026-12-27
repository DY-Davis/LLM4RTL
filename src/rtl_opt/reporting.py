from pathlib import Path
from .storage import write_json
from .critical_path import path_hint


def report(workdir, summary):
    workdir = Path(workdir)
    write_json(workdir / "summary.json", summary)
    baseline, final = summary.get("baseline_metrics") or {}, summary.get("final_metrics") or {}
    lines = ["# LLM4RTL Run", "", f"Status: **{summary['status']}**",
             f"Execution mode: **{summary['mode']}**", "",
             f"Selected source: **{summary.get('winner_origin') or 'unavailable'}**", "",
             "See final evidence for proof scope or sampled checks. NLDM is a pre-layout estimate.",
             "No official quality score is calculated.", "",
             "| Metric | Baseline | Final |", "|---|---:|---:|"]
    for key in ("area", "depth", "est_delay_ps", "cells"):
        lines.append(f"| {key} | {baseline.get(key, '—')} | {final.get(key, '—')} |")
    if summary.get("baseline_setup"):
        before, after = summary["baseline_setup"], summary.get("final_setup") or {}
        lines.append(f"| OpenSTA required period (ps) | {before['required_period_ps']} | "
                     f"{after.get('required_period_ps', '—')} |")
        lines += ["", f"OpenSTA at {before['period_ns']} ns | {summary['setup_status']}"]
    lines += ["", "Area unit: " + str(baseline.get("area_unit", "unknown")),
              "", f"NLDM screen: {summary.get('timing_status')} (limit {summary.get('delay_limit_ps')} ps).",
              "", "Validation: " + str(summary.get("validation_level", "INCONCLUSIVE")),
              "", "Stop reason: " + summary.get("stop_reason", ""),
              "", "Budget accounting:", "", chr(96)*3 + "json"]
    import json
    lines += [json.dumps(summary.get("budget", {}), indent=2), chr(96)*3, "",
              "## Candidates", "", "| ID | Source | Strategy | Status | Repairs | Area delta | Delay delta (ps) | Setup delta vs original (ps) |",
              "|---|---|---|---|---:|---:|---:|---:|"]
    for item in summary.get("candidates", []):
        changes = item.get("deltas", {})
        lines.append(f"| {item['id']} | {item.get('origin', '—')} | {item.get('strategy', {}).get('id', '—')} | "
                     f"{item['status']} | {item['repairs']} | {changes.get('area', '—')} | "
                     f"{changes.get('est_delay_ps', '—')} | {(item.get('setup') or {}).get('delta_ps', '—')} |")
    lines += ["", "Area and NLDM deltas compare against the parent. Positive means an increase."]
    paths = [("Baseline", summary.get("baseline_setup"))]
    paths.extend((c["id"], c.get("setup")) for c in summary.get("candidates", []))
    paths.extend((c["id"] + " (diagnostic)", c.get("diagnostic_setup"))
                 for c in summary.get("candidates", []))
    paths.append(("Final", summary.get("final_setup")))
    if any(path_hint(setup) for _, setup in paths):
        lines += ["", "## Critical paths", ""]
        for label, setup in paths:
            if path_hint(setup):
                lines.append(f"- **{label}** {path_hint(setup)}")
    if summary.get("error"):
        lines += ["", "Error: " + summary["error"].replace("\n", " ")[:2000]]
    (workdir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
