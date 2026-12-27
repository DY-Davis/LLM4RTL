"""Dual-flow measurement, combinational SAT proofs and local scenario estimates."""
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .analysis import load_script
from .models import Metrics
from .storage import write_json
from .runner import run_tool, ys_quote
from .search import improves, timing_status


@dataclass
class DemoCompatMetrics:
    area: float | None
    ltp_depth: int | None
    status: str = "OK"
    unknown_cells: tuple[str, ...] = ()
    partial_area: float | None = None


def parse_demo_metrics(log: str, top: str) -> DemoCompatMetrics:
    """Prefer the hierarchy total and use only paths belonging to the requested top."""
    name = r"\\?" + re.escape(top)
    area_pattern = rf"Chip area for (top )?module '{name}':\s*(\d+(?:\.\d+)?)\s*$"
    areas = re.findall(area_pattern, log, re.M)
    depths = re.findall(rf"Longest topological path in {name} \(length=(\d+)\):", log)
    if not areas or not depths:
        return DemoCompatMetrics(None, None, "METRIC_ERROR")
    totals = [value for prefix, value in areas if prefix]
    area = float(totals[-1] if totals else areas[-1][1])
    depth = int(depths[-1])
    # Hierarchical stat can report a parent placeholder as unknown before
    # accounting for every instance in the hierarchy total.
    modules = set(re.findall(r"^=== \\?(\S+) ===\s*$", log, re.M)) if totals else set()
    unknown = {v.lstrip("\\") for v in re.findall(r"Area for cell type (\S+) is unknown!", log)}
    missing = tuple(sorted(unknown - modules))
    if missing:
        return DemoCompatMetrics(None, depth, "INCOMPLETE_AREA", missing, area)
    return DemoCompatMetrics(area, depth)


def evaluate_demo_compat(cfg, sources, workdir, timeout) -> DemoCompatMetrics:
    """Evaluate RTL with the exact upstream opti_demo/run_demo.sh Yosys flow."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    opts = ["-sv"]
    opts += ["-I" + ys_quote(p) for p in cfg.include_dirs]
    opts += ["-D" + k + "=" + str(v) for k, v in cfg.defines.items()]
    lines = ["read_verilog " + " ".join(opts + [ys_quote(p) for p in sources])]
    for name, value in cfg.parameters.items():
        lines.append(f"chparam -set {name} {value} {cfg.top}")
    lines += [
        "read_liberty -lib " + ys_quote(cfg.liberty),
        f"hierarchy -check -top {cfg.top}",
        "proc", "opt", "techmap", "opt",
        "abc -exe " + ys_quote(cfg.abc) + " -liberty " + ys_quote(cfg.liberty),
        "stat -liberty " + ys_quote(cfg.liberty),
        "ltp",
    ]
    sf = workdir / "demo_compat.ys"
    sf.write_text("\n".join(lines), encoding="utf-8")
    result = run_tool([cfg.yosys, "-Q", "-T", "-s", sf], workdir, timeout(), "demo-compat")
    if result.status != "OK":
        return DemoCompatMetrics(None, None, result.status)
    return parse_demo_metrics(result.stdout, cfg.top)


def check_comb_equivalence(cfg, original_sources, candidate_sources, workdir, timeout) -> dict:
    """Require a SAT success for every declared input partition."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    partitions = [""]
    if cfg.formal_input_values:
        name, values = next(iter(cfg.formal_input_values.items()))
        if (len(cfg.formal_input_values) != 1 or not re.fullmatch(r"[A-Za-z_]\w*", name)
                or not values or any(type(v) is not int or v < 0 for v in values)):
            raise ValueError("Invalid SAT partition")
        partitions = [f" -set in_{name} {v}" for v in values]
    script = [
        *load_script(cfg, original_sources),
        f"rename {cfg.top} gold", "design -stash gold_d",
        *load_script(cfg, candidate_sources),
        f"rename {cfg.top} gate", "design -stash gate_d",
        "design -copy-from gold_d -as gold gold",
        "design -copy-from gate_d -as gate gate",
        "miter -equiv -flatten -make_assert gold gate miter",
        "opt -fast miter",
        *(f"sat -prove-asserts -set-def-inputs -show-inputs{part} miter" for part in partitions),
    ]
    sf = workdir / "equiv.ys"
    sf.write_text("\n".join(script) + "\n", encoding="utf-8")
    result = run_tool([cfg.yosys, "-Q", "-T", "-s", sf], workdir, timeout(), "formal-comb")
    log = result.stdout
    passed = log.count("SAT proof finished - no model found: SUCCESS!")
    witness = "SAT proof finished - model found: FAIL!"
    if witness in log:
        status = "FAILED"
    elif result.status == "TIMEOUT":
        status = "TIMEOUT"
    elif result.status == "OK" and passed == len(partitions):
        status = "PROVEN"
    else:
        status = "UNKNOWN"
    report = {"formal_status": status, "domain": cfg.formal_input_values,
              "partitions": len(partitions), "proven": passed,
              "validation_upgrade": "FORMAL_PASS" if status == "PROVEN" else None}
    if status == "FAILED":
        table = log.split(witness, 1)[1].split("Executing SAT")[0]
        report["witness"] = "\n".join(line.strip() for line in table.splitlines()
                                      if line.lstrip().startswith("\\in_"))[:1400]
    write_json(workdir / "proof.json", report)
    return report


def classify_netlist_gain(
    baseline: Metrics,
    candidate: Metrics,
    demo_base: DemoCompatMetrics | None = None,
    demo_cand: DemoCompatMetrics | None = None,
    max_delay_ps: float | None = None,
) -> dict:
    """Classify netlist change into STRUCTURAL_GAIN / MARGINAL_OR_JITTER / NO_GAIN."""
    area_gain_pct = (baseline.area - candidate.area) / baseline.area * 100.0 if baseline.area > 0 else 0.0
    depth_delta = candidate.depth - baseline.depth
    delay_gain_pct = None
    if baseline.est_delay_ps and candidate.est_delay_ps:
        delay_gain_pct = (baseline.est_delay_ps - candidate.est_delay_ps) / baseline.est_delay_ps * 100.0
    ff_delta = None
    if baseline.seq_cells is not None and candidate.seq_cells is not None:
        ff_delta = candidate.seq_cells - baseline.seq_cells

    demo_agrees = None
    demo_area_gain_pct = None
    if demo_base and demo_cand and demo_base.status == "OK" and demo_cand.status == "OK" and demo_base.area > 0:
        demo_area_gain_pct = (demo_base.area - demo_cand.area) / demo_base.area * 100.0
        demo_agrees = (demo_cand.area < demo_base.area - 1e-9) and (demo_cand.ltp_depth <= demo_base.ltp_depth)

    timing = timing_status(candidate, baseline, max_delay_ps)
    accepted = improves(candidate, baseline, baseline, max_delay_ps)
    if not accepted:
        grade = "NO_GAIN"
    else:
        delay_ok = delay_gain_pct is None or delay_gain_pct >= -2.0
        strong_structural = (
            (ff_delta is not None and ff_delta < 0)
            or (area_gain_pct >= 2.0 and delay_ok and (demo_agrees is not False))
            or (area_gain_pct >= 0.5 and depth_delta < 0 and delay_ok)
        )
        grade = "STRUCTURAL_GAIN" if strong_structural else "MARGINAL_OR_JITTER"

    return {
        "accepted": accepted,
        "timing_status": timing,
        "quality_grade": grade,
        "area_gain_pct": round(area_gain_pct, 3),
        "depth_delta": depth_delta,
        "est_delay_gain_pct": round(delay_gain_pct, 3) if delay_gain_pct is not None else None,
        "ff_cells_delta": ff_delta,
        "demo_compat_agrees": demo_agrees,
        "demo_area_gain_pct": round(demo_area_gain_pct, 3) if demo_area_gain_pct is not None else None,
    }


def _interp_score(value: float, low: float, mid: float, high: float) -> float:
    """Piecewise linear score in [0, 100]: low->0, mid->50, high->95, capped at 100."""
    if value <= low:
        return 0.0
    if high <= low:
        return 100.0 if value > low else 0.0
    if value <= mid and mid > low:
        return 50.0 * (value - low) / (mid - low)
    if value <= high and high > mid:
        return 50.0 + 45.0 * (value - mid) / (high - mid)
    extra = 5.0 * min(1.0, (value - high) / max(abs(high - mid), 1.0))
    return min(100.0, 95.0 + extra)


def _cost_score(value: float | None, good: float, ok: float, poor: float) -> float:
    """Lower is better (tokens or runtime seconds) -> [0, 100]."""
    if value is None or not math.isfinite(value):
        return 40.0
    if value <= good:
        return 100.0
    if value <= ok:
        return 100.0 - 40.0 * (value - good) / max(ok - good, 1e-9)
    if value <= poor:
        return 60.0 - 45.0 * (value - ok) / max(poor - ok, 1e-9)
    return max(0.0, 15.0 * poor / max(value, 1e-9))


def predict_case_score(
    *,
    positive_gain: bool,
    area_gain_pct: float,
    delay_gain_pct: float,
    tokens: float | None,
    runtime_seconds: float | None,
    a_weight: float,
    demo_area_anchor: float = 5.0,
    headroom_area_anchor: float = 20.0,
    headroom_delay_anchor: float = 15.0,
) -> dict:
    """Estimate a single case score (0-100) under the course formula (internal estimate only)."""
    if not positive_gain:
        return {
            "positive_gain": False,
            "s_area": 0.0,
            "s_delay": 0.0,
            "s_token": 0.0,
            "s_runtime": 0.0,
            "s_opt": 0.0,
            "base_component": 0.0,
            "case_score_100": 0.0,
        }
    s_area = _interp_score(area_gain_pct, 0.0, max(demo_area_anchor, 1.0),
                           max(headroom_area_anchor, demo_area_anchor + 1.0))
    # Non-increasing delay starts at 55; real reduction climbs toward 100.
    s_delay = 55.0 + 45.0 * min(1.0, max(0.0, delay_gain_pct) / max(headroom_delay_anchor, 1.0))
    if delay_gain_pct < 0:
        s_delay = max(0.0, 55.0 + 3.0 * delay_gain_pct)
    s_token = _cost_score(tokens, good=10000.0, ok=30000.0, poor=80000.0)
    s_runtime = _cost_score(runtime_seconds, good=25.0, ok=75.0, poor=200.0)
    s_opt = 0.5 * s_area + 0.3 * s_delay + 0.1 * s_token + 0.1 * s_runtime
    total = (1.0 - a_weight) * s_opt + 100.0 * a_weight
    return {
        "positive_gain": True,
        "s_area": round(s_area, 2),
        "s_delay": round(s_delay, 2),
        "s_token": round(s_token, 2),
        "s_runtime": round(s_runtime, 2),
        "s_opt": round(s_opt, 2),
        "base_component": round(100.0 * a_weight, 2),
        "case_score_100": round(total, 2),
    }


def predict_course_scores(
    case_records: list[dict],
    *,
    flow_points: tuple[float, float, float] = (26.0, 28.0, 30.0),
    report_points: tuple[float, float, float] = (7.0, 8.5, 9.5),
    hidden_pass_rate: tuple[float, float, float] | None = None,
) -> dict:
    """Compute pessimistic / baseline / optimistic internal course total score intervals.

    Never claims official course grades; separates deterministic floor scores from
    synthetic-cohort rank estimates.
    """
    scenarios = [
        ("pessimistic", 0.20, 0.45, flow_points[0], report_points[0], 0),
        ("baseline", 0.30, 0.50, flow_points[1], report_points[1], 1),
        ("optimistic", 0.35, 0.60, flow_points[2], report_points[2], 2),
    ]
    comb_cases = [r for r in case_records if r.get("category") == "comb"]
    seq_cases = [r for r in case_records if r.get("category") == "seq"]
    seq_gain_rate = (sum(1 for r in seq_cases if r.get("positive_gain")) / len(seq_cases)
                     if seq_cases else 0.0)
    if hidden_pass_rate is None:
        # Conservative transfer from sequential public cases when no unseen blind test is provided.
        hidden_pass_rate = (
            max(0.0, seq_gain_rate * 0.5),
            max(0.0, seq_gain_rate * 0.75),
            min(1.0, seq_gain_rate * 1.0 + (0.15 if seq_gain_rate > 0 else 0.0)),
        )

    out = {"is_official_grade": False, "scenarios": {}, "per_case_baseline": []}
    for label, a_pub, a_hid, flow_pt, report_pt, idx in scenarios:
        comb_scores = []
        seq_scores = []
        for rec in comb_cases:
            sc = predict_case_score(
                positive_gain=bool(rec.get("positive_gain")),
                area_gain_pct=float(rec.get("area_gain_pct", 0.0)),
                delay_gain_pct=float(rec.get("delay_gain_pct", 0.0)),
                tokens=rec.get("tokens"),
                runtime_seconds=rec.get("runtime_seconds"),
                a_weight=a_pub,
                demo_area_anchor=float(rec.get("demo_area_anchor", 5.0)),
                headroom_area_anchor=float(rec.get("headroom_area_anchor", 20.0)),
            )
            comb_scores.append(sc["case_score_100"])
            if label == "baseline":
                out["per_case_baseline"].append({"case": rec["case"], "category": "comb", **sc})
        for rec in seq_cases:
            sc = predict_case_score(
                positive_gain=bool(rec.get("positive_gain")),
                area_gain_pct=float(rec.get("area_gain_pct", 0.0)),
                delay_gain_pct=float(rec.get("delay_gain_pct", 0.0)),
                tokens=rec.get("tokens"),
                runtime_seconds=rec.get("runtime_seconds"),
                a_weight=a_pub,
                demo_area_anchor=float(rec.get("demo_area_anchor", 5.0)),
                headroom_area_anchor=float(rec.get("headroom_area_anchor", 20.0)),
            )
            seq_scores.append(sc["case_score_100"])
            if label == "baseline":
                out["per_case_baseline"].append({"case": rec["case"], "category": "seq", **sc})

        comb_pts = 15.0 * (sum(comb_scores) / (100.0 * len(comb_scores))) if comb_scores else 0.0
        seq_pts = 15.0 * (sum(seq_scores) / (100.0 * len(seq_scores))) if seq_scores else 0.0
        avg_seq_opt = (sum(seq_scores) / len(seq_scores)) if seq_scores else 0.0
        # For hidden cases, model expected positive-gain fraction * (base + expected opt).
        hid_rate = hidden_pass_rate[idx]
        hid_single = (100.0 * a_hid + (1.0 - a_hid) * max(40.0, avg_seq_opt)) if hid_rate > 0 else 0.0
        hid_pts = 30.0 * hid_rate * (hid_single / 100.0)
        total = flow_pt + comb_pts + seq_pts + hid_pts + report_pt
        out["scenarios"][label] = {
            "a_public": a_pub,
            "a_hidden": a_hid,
            "flow_30": round(flow_pt, 2),
            "public_comb_15": round(comb_pts, 2),
            "public_seq_15": round(seq_pts, 2),
            "hidden_30": round(hid_pts, 2),
            "report_10": round(report_pt, 2),
            "predicted_total_100": round(total, 2),
            "deterministic_public_floor_30": round(
                3.75 * a_pub * sum(1 for r in (comb_cases + seq_cases) if r.get("positive_gain")), 2
            ),
        }
    return out
