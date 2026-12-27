"""A real LangGraph workflow; side effects and artifacts live in RunContext."""
import os
import shutil
import time
import uuid
import sys
from importlib.metadata import version
from dataclasses import asdict
from pathlib import Path
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from . import __version__
from .agent import build_prompt, build_repair_prompt, extract_rtl
from .baseline import run_baseline
from .budget import Budget, adaptive_target, should_stop_exploring
from .evaluation import evaluate
from .sta import setup_check
from .critical_path import path_hint
from .llm import ModelClient
from .models import CandidateRecord, Metrics, PipelineError, RunState
from .reporting import report
from .reuse import prior_candidate
from .structural import proposals
from .runner import run_tool
from .strategy import describe_change, measure_change, plan_strategy
from .search import improves, stop_reason, timing_status
from .storage import append_json, digest, file_hash, input_manifest, write_json
from .verification import verify_candidate


class GraphState(TypedDict):
    stage: str


def doctor(cfg, workdir, timeout=None):
    checks = {}
    tools = [(cfg.yosys, ["-V"]), (cfg.abc, ["-c", "version"]),
                       (cfg.iverilog, ["-V"]), (cfg.vvp, ["-V"])]
    if cfg.sta:
        tools.append((cfg.sta, ["-version"]))
    for tool, args in tools:
        result = run_tool([tool, *args], workdir, timeout() if timeout else cfg.tool_timeout,
                          Path(tool).name + "-doctor")
        checks[tool] = {"status": result.status,
                        "version": (result.stdout or result.stderr).splitlines()[:2]}
    checks["liberty"] = {"status": "OK" if Path(cfg.liberty).is_file() else "ERROR"}
    checks["model"] = {
        "status": "MOCK" if cfg.llm.backend == "mock" else
                  "CONFIGURED" if os.environ.get(cfg.llm.api_key_env) else "NOT_CONFIGURED",
        "backend": cfg.llm.backend, "model": cfg.llm.model}
    return checks


class RunContext:
    def __init__(self, cfg, command="optimize", *, from_run=None):
        self.from_run = from_run
        self.prior = None
        self.reuse = None
        self.local_queue = []
        self.local_count = 0
        self.cfg, self.command = cfg, command
        run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
        self.root = Path(cfg.output_dir) / run_id
        self.root.mkdir(parents=True)
        self.state = RunState(run_id)
        self.budget = Budget(cfg.budget, self.root / "usage.jsonl")
        self.client = ModelClient(cfg.llm, self.budget)
        self.profile = self.baseline = self.baseline_validation = None
        self.best_metrics = None
        self.baseline_setup = self.final_setup = None
        self.best_path = cfg.sources[0]
        self.feedback = ""
        self.history = []
        self.error = ""
        self.seen = {file_hash(cfg.sources[0])}
        self.cache = {}
        self.netlists = {}
        self.inputs = input_manifest(cfg)
        snapshots = {}
        snapshot_dir = self.root / "inputs"
        snapshot_dir.mkdir()
        for index, path in enumerate(self.inputs):
            if path == cfg.liberty:
                continue
            destination = snapshot_dir / f"{index:03d}-{Path(path).name}"
            shutil.copyfile(path, destination)
            snapshots[path] = str(destination.relative_to(self.root))
        self.mode = "MOCK" if cfg.llm.backend == "mock" and command == "optimize" else "EDA_ONLY"
        if cfg.llm.backend == "deepseek" and command == "optimize":
            self.mode = "REAL_MODEL"
        if command == "structural":
            self.mode = "STRUCTURAL"
        if command == "replay":
            self.mode = "REPLAY"
        write_json(self.root / "config.json", cfg.public_dict())
        write_json(self.root / "manifest.json",
                   {"run_id": run_id, "mode": self.mode, "inputs": self.inputs,
                    "config_hash": digest(cfg.public_dict()), "software_version": __version__,
                    "snapshots": snapshots, "python": sys.version.split()[0],
                    "packages": {p: version(p) for p in ("langgraph", "pyvcd")}})
        self.checkpoint("created")

    def timeout(self, final=False):
        return self.budget.timeout(self.cfg.tool_timeout, final)

    def checkpoint(self, stage):
        write_json(self.root / "checkpoint.json", self.state)
        append_json(self.root / "events.jsonl",
                    {"stage": stage, "seconds": self.budget.summary()["seconds"],
                     "best": self.state.best_id, "stop": self.state.stop_reason})

    @property
    def delay_limit(self):
        if self.cfg.max_delay_ps is not None:
            return self.cfg.max_delay_ps
        return self.baseline.est_delay_ps if self.baseline else None

    def sources(self, path):
        return [str(path), *self.cfg.sources[1:]]

    def prepare(self, _):
        if self.command == "replay" and not self.from_run:
            raise PipelineError("REUSE_ERROR", "Replay requires a prior run")
        if self.from_run:
            source, self.reuse = prior_candidate(self.from_run, self.cfg)
            self.prior = extract_rtl(source, self.cfg.top)
            write_json(self.root / "reuse.json", self.reuse)
        checks = doctor(self.cfg, self.root / "doctor", self.timeout)
        write_json(self.root / "doctor.json", checks)
        if any(c["status"] != "OK" for name, c in checks.items() if name != "model"):
            raise PipelineError("TOOL_ERROR", "Required tool unavailable; see doctor.json")
        if self.command == "optimize" and checks["model"]["status"] == "NOT_CONFIGURED":
            raise PipelineError("MODEL_CONFIG_ERROR", "Real model API key not configured")
        self.profile, self.baseline, self.baseline_validation = run_baseline(
            self.cfg, self.root / "baseline", self.timeout)
        if self.cfg.sta:
            self.baseline_setup = setup_check(self.cfg, self.root / "baseline", self.baseline, self.timeout)
        self.soft_limit = (adaptive_target(self.baseline, self.cfg.budget.max_tokens)
                           if self.cfg.budget.adaptive else None)
        self.best_metrics = self.baseline
        self.best_setup = self.baseline_setup
        if self.baseline.netlist_id:
            self.netlists[(self.baseline.evaluator_id, self.baseline.netlist_id)] = "baseline"
        if self.command in ("structural", "optimize"):
            limit = self.cfg.structural_candidates
            if self.command == "structural":
                limit = limit or self.cfg.budget.max_candidates
            limit = min(limit, self.cfg.budget.max_candidates - int(self.prior is not None))
            if limit:
                self.local_queue = proposals(self.cfg, self.profile,
                                             self.root / "baseline/analysis/design.json", limit)
                self.local_count = len(self.local_queue)
                write_json(self.root / "structural.json", [
                    {"family": proposal.family, "parameters": proposal.parameters}
                    for proposal in self.local_queue])
                if self.command == "structural" and self.prior is None and not self.local_queue:
                    self.state.stop_reason = "NO_STRUCTURAL_MATCH"
        if self.command == "baseline":
            self.state.stop_reason = "BASELINE_ONLY"
        self.checkpoint("baseline")
        return {"stage": "baseline"}

    def sat_timeout(self, final=False):
        return self.budget.timeout(self.cfg.formal_timeout or self.cfg.tool_timeout, final)

    def route_start(self, _):
        reason = self.state.stop_reason or stop_reason(self.state, self.cfg, self.budget)
        if (not reason and self.soft_limit is not None and not self.budget.unknown_usage
                and should_stop_exploring(self.state.candidates, self.budget.tokens,
                                          self.budget.calls, self.soft_limit)):
            reason = "ADAPTIVE_TOKEN_LIMIT"
        if reason:
            self.state.stop_reason = reason
            return "finalize"
        return "generate"

    @property
    def current(self):
        return self.state.candidates[-1]

    def generate(self, _):
        candidate_id = f"c{len(self.state.candidates)+1:03d}"
        path = self.root / "candidates" / candidate_id / "r0" / "candidate.v"
        path.parent.mkdir(parents=True)
        record = CandidateRecord(candidate_id, str(path), self.state.best_id)
        if self.prior is not None:
            path.write_text(self.prior, encoding="utf8")
            self.prior = None
            self.seen.add(file_hash(path))
            record.origin = "prior"
            record.strategy = {"id": "prior_candidate", "source": self.reuse}
            write_json(path.parent.parent / "strategy.json", record.strategy)
            record.status = "GENERATED"
            self.state.candidates.append(record)
            self.checkpoint("reuse")
            return {"stage": record.status}
        if self.local_queue:
            option = self.local_queue.pop(0)
            record.origin = "structural"
            record.parent_id = "baseline"
            record.strategy = {"id": option.family, "parameters": option.parameters}
            write_json(path.parent.parent / "strategy.json", record.strategy)
            self.state.candidates.append(record)
            path.write_text(option.rtl, encoding="utf8")
            source_hash = file_hash(path)
            record.status = "DUPLICATE" if source_hash in self.seen else "GENERATED"
            if record.status == "DUPLICATE":
                record.feedback = "Previously evaluated source"
            self.seen.add(source_hash)
            self.checkpoint("structural")
            return {"stage": record.status}
        if self.cfg.llm.backend == "mock":
            record.origin = "mock"
        if self.cfg.use_strategy:
            record.strategy = plan_strategy(self.profile, self.best_metrics, self.state.candidates,
                                            parent_setup=self.best_setup)
            hint = path_hint(self.best_setup)
            if hint:
                record.strategy["parent_timing"] = hint
            write_json(path.parent.parent / "strategy.json", record.strategy)
        self.state.candidates.append(record)
        self.last_source = None
        return self._generate(False)

    def repair(self, _):
        self.current.repairs += 1
        path = Path(self.current.path).parent.parent / f"r{self.current.repairs}" / "candidate.v"
        path.parent.mkdir(parents=True)
        self.current.path = str(path)
        return self._generate(True)

    def _generate(self, repair):
        record = self.current
        if repair:
            original = Path(self.cfg.sources[0]).read_text(encoding="utf-8")
            prompt = build_repair_prompt(self.cfg, self.profile, original, self.last_source,
                                         record.validation, self.feedback, record.strategy)
        else:
            source = Path(self.best_path).read_text(encoding="utf-8")
            prompt = build_prompt(self.cfg, self.profile, source, asdict(self.baseline),
                                  asdict(self.best_metrics), self.feedback, self.history, record.strategy)
        record.validation = {}
        workdir = Path(record.path).parent
        (workdir / "prompt.txt").write_text(prompt, encoding="utf-8")
        try:
            text = self.client.complete(prompt)
            (workdir / "response.txt").write_text(text, encoding="utf-8")
            source = extract_rtl(text, self.cfg.top)
            self.last_source = source
            Path(record.path).write_text(source, encoding="utf-8")
            source_hash = file_hash(record.path)
            if source_hash in self.seen:
                record.status = "DUPLICATE"
                record.feedback = "Previously evaluated source; choose a different structural strategy."
            else:
                self.seen.add(source_hash)
                record.status = "GENERATED"
        except PipelineError as exc:
            record.status, record.feedback = exc.status, str(exc)
            if exc.status != "MODEL_OUTPUT_ERROR":
                self.state.stop_reason = exc.status
                if exc.status != "BUDGET_EXHAUSTED":
                    self.error = str(exc)
        self.feedback = record.feedback
        self.checkpoint("repair" if repair else "generate")
        return {"stage": record.status}

    def verify(self, _):
        record = self.current
        result = verify_candidate(self.cfg, self.profile, self.sources(record.path),
                          Path(record.path).parent / "validation", self.timeout,
                                  sat_timeout=self.sat_timeout)
        record.validation = asdict(result)
        record.status, record.feedback = result.status, result.message
        self.feedback = result.message
        if result.status in ("INCONCLUSIVE", "SIM_ERROR", "TIMEOUT", "BUDGET_EXHAUSTED",
                              "FORMAL_TIMEOUT", "FORMAL_UNKNOWN",
                              "CONFIG_ERROR", "NEEDS_CONFIG", "UNSUPPORTED"):
            self.state.stop_reason = result.status
            self.error = result.message
        self.checkpoint("verify")
        return {"stage": result.status}

    def route_candidate(self, _):
        record = self.current
        if record.status == "GENERATED":
            return "verify"
        if record.status == "PASS":
            return "evaluate"
        if record.origin in ("prior", "structural"):
            return "record"
        if (not self.state.stop_reason and record.status in
                ("RTL_ERROR", "SIM_COMPILE_ERROR", "INTERFACE_ERROR", "MISMATCH",
                 "CANDIDATE_UNKNOWN", "FORMAL_FAIL", "MODEL_OUTPUT_ERROR")
                and record.repairs < self.cfg.budget.max_repairs
                and not stop_reason_for_repair(self.cfg, self.budget)):
            return "repair"
        return "record"

    def eligible(self, record):
        if not record.metrics or record.duplicate_of or record.validation.get("status") != "PASS":
            return False
        if self.cfg.sta and (not record.setup or record.setup["status"] != "STA_PASS"):
            return False
        return improves(Metrics(**record.metrics), self.baseline, self.baseline, self.cfg.max_delay_ps)

    def measure(self, _):
        record = self.current
        try:
            if input_manifest(self.cfg) != self.inputs:
                raise PipelineError("INPUT_CHANGED", "Original inputs changed during the run")
            key = digest([file_hash(record.path), self.inputs, self.baseline.evaluator_id])
            if key in self.cache:
                metrics = self.cache[key]
            else:
                metrics = evaluate(self.cfg, self.sources(record.path),
                                   Path(record.path).parent / "evaluation", self.timeout)
                self.cache[key] = metrics
            record.metrics = asdict(metrics)
            parent = self.baseline if record.parent_id == "baseline" else self.best_metrics
            record.deltas = measure_change(parent, metrics)
            timing = timing_status(metrics, self.baseline, self.cfg.max_delay_ps)
            record.status = "MEASURED" if timing == "TIMING_PASS" else timing
            if metrics.netlist_id:
                signature = (metrics.evaluator_id, metrics.netlist_id)
                record.duplicate_of = self.netlists.get(signature)
                self.netlists.setdefault(signature, record.id)
            if record.duplicate_of:
                record.status = "NETLIST_DUPLICATE"
            elif self.cfg.sta and improves(metrics, self.baseline, self.baseline, self.cfg.max_delay_ps):
                record.setup = setup_check(self.cfg, Path(record.path).parent, metrics,
                                           self.timeout, self.baseline_setup)
                if record.setup["status"] != "STA_PASS":
                    record.status = "STA_RISK"
            elif (self.cfg.sta and self.cfg.use_strategy and record.status == "TIMING_RISK"
                  and metrics.area < self.baseline.area and metrics.depth <= self.baseline.depth
                  and metrics.est_delay_ps <= 1.05 * self.delay_limit):
                # A near miss can inform the next request, but cannot enter the eligible list.
                try:
                    record.diagnostic_setup = setup_check(self.cfg, Path(record.path).parent, metrics,
                                                          self.timeout, self.baseline_setup)
                except PipelineError as exc:
                    if exc.status != "STA_ERROR":
                        raise
                    record.diagnostic_setup = {"status": "STA_ERROR", "message": str(exc)}
            if self.eligible(record) and metrics.area < self.best_metrics.area - 1e-9:
                self.best_metrics, self.best_path = metrics, record.path
                self.best_setup = record.setup
                self.state.best_id = record.id
                record.status = "IMPROVED"
            record.feedback = (f"{record.status}: area={metrics.area}, depth={metrics.depth}, "
                               f"est_delay_ps={metrics.est_delay_ps}, limit_ps={self.delay_limit}")
            if record.strategy:
                record.feedback = describe_change(record, self.baseline, self.delay_limit)
            if record.setup:
                record.feedback += (f" OpenSTA {record.setup['status']}, setup slack "
                                    f"{record.setup['slack_ns']} ns, required period delta "
                                    f"{record.setup['delta_ps']} ps versus original.")
                if record.strategy and path_hint(record.setup):
                    record.feedback += " Candidate path: " + path_hint(record.setup)
            if record.diagnostic_setup and path_hint(record.diagnostic_setup):
                record.feedback += " Diagnostic only, NLDM still fails. " + path_hint(record.diagnostic_setup)
            if record.duplicate_of:
                record.feedback += (f" Same mapped pins and cells as {record.duplicate_of}. "
                                    "Change the datapath or state representation.")
        except PipelineError as exc:
            record.status, record.feedback = exc.status, str(exc)
            if exc.status in ("INPUT_CHANGED", "BUDGET_EXHAUSTED", "TIMEOUT", "STA_ERROR"):
                self.state.stop_reason = exc.status
                if exc.status != "BUDGET_EXHAUSTED":
                    self.error = str(exc)
        self.feedback = record.feedback
        self.checkpoint("evaluate")
        return {"stage": record.status}

    def record(self, _):
        rec = self.current
        self.state.no_gain = 0 if rec.status == "IMPROVED" else self.state.no_gain + 1
        if rec.metrics:
            delta_a = (rec.metrics["area"] - self.baseline.area) / self.baseline.area * 100
            summary = (f"{rec.id}: status={rec.status} repairs={rec.repairs} "
                       f"area={rec.metrics['area']:.3f} ({delta_a:+.2f}%) "
                       f"depth={rec.metrics['depth']} delay_ps={rec.metrics['est_delay_ps']}")
        else:
            note = rec.feedback.replace("\n", " ")[:140]
            summary = f"{rec.id}: status={rec.status} repairs={rec.repairs} note={note}"
        if rec.strategy:
            summary += f" strategy={rec.strategy['id']}"
        if rec.duplicate_of:
            summary += f" duplicate_of={rec.duplicate_of}"
            last = self.state.candidates[-2:]
            if len(last) == 2 and all(r.duplicate_of == rec.duplicate_of for r in last):
                self.state.stop_reason = "REPEATED_NETLIST"
        if self.command == "structural" and not self.local_queue and not self.state.stop_reason:
            self.state.stop_reason = "STRUCTURAL_COMPLETE"
        if self.command == "replay" and not self.state.stop_reason:
            self.state.stop_reason = "REPLAY_COMPLETE"
        self.history.append(summary)
        write_json(Path(rec.path).parent.parent / "record.json", rec)
        self.checkpoint("candidate-complete")
        return {"stage": "record"}

    def finalize(self, _):
        final = self.root / "final"
        final.mkdir(exist_ok=True)
        options = [(c.id, c.path, Metrics(**c.metrics), c.setup) for c in self.state.candidates
                   if self.eligible(c)]
        options.sort(key=lambda x: (x[2].area, x[2].depth))
        options.append(("baseline", self.cfg.sources[0], self.baseline, self.baseline_setup))
        self.final_metrics = None
        self.final_validation = "INCONCLUSIVE"
        for index, (ident, path, expected, expected_setup) in enumerate(options):
            if input_manifest(self.cfg) != self.inputs:
                raise PipelineError("INPUT_CHANGED", "Inputs changed before final revalidation")
            checkdir = final / f"recheck-{index}"
            result = verify_candidate(self.cfg, self.profile, self.sources(path), checkdir / "validation",
                              lambda: self.timeout(True), seed=self.cfg.seed + 1000003,
                              sat_timeout=lambda: self.sat_timeout(True))
            if result.status != "PASS":
                continue
            try:
                measured = evaluate(self.cfg, self.sources(path), checkdir / "evaluation",
                                    lambda: self.timeout(True))
                if self.cfg.sta:
                    setup = setup_check(self.cfg, checkdir, measured, lambda: self.timeout(True),
                                        self.baseline_setup)
                    # Path names can differ for tied paths. Require identical timing, not instance names.
                    drift = any(setup[k] != expected_setup[k] for k in
                                ("period_ns", "slack_ns", "required_period_ps", "status"))
                    if drift or (ident != "baseline" and setup["status"] != "STA_PASS"):
                        write_json(checkdir / "recheck.json", {"candidate": ident, "status": "STA_DRIFT",
                                   "expected": expected_setup, "actual": setup})
                        continue
            except PipelineError as exc:
                write_json(checkdir / "recheck.json",
                           {"candidate": ident, "status": exc.status, "message": str(exc)})
                if ident == "baseline" or exc.status in ("INPUT_CHANGED", "BUDGET_EXHAUSTED"):
                    raise
                continue
            if (measured.evaluator_id != expected.evaluator_id
                    or abs(measured.area - expected.area) > 1e-6
                    or measured.netlist_id != expected.netlist_id
                    or measured.depth != expected.depth
                    or measured.est_delay_ps != expected.est_delay_ps
                    or (ident != "baseline" and not improves(
                        measured, self.baseline, self.baseline, self.cfg.max_delay_ps))):
                write_json(checkdir / "recheck.json", {"candidate": ident, "status": "METRIC_DRIFT",
                           "expected": asdict(expected), "actual": asdict(measured)})
                continue
            shutil.copyfile(path, final / "optimized.v")
            self.final_metrics = measured
            self.final_setup = setup if self.cfg.sta else None
            self.final_validation = result.validation_level
            self.final_evidence = asdict(result)
            self.state.best_id = ident
            self.state.status = ("BASELINE_OK" if self.command == "baseline" else
                                 "NO_IMPROVEMENT" if ident == "baseline" else "IMPROVED")
            if self.final_setup and self.final_setup["status"] != "STA_PASS":
                self.state.status = "STA_CONSTRAINT_UNMET"
            if self.error:
                self.state.status = "ERROR_WITH_VALIDATED_FALLBACK"
            break
        else:
            self.state.status = "FINAL_VALIDATION_ERROR"
        self.checkpoint("finalize")
        return {"stage": "finished"}

    def run(self):
        try:
            build_graph(self).invoke({"stage": "start"}, {"recursion_limit": 10000})
        except PipelineError as exc:
            self.state.status, self.error = exc.status, str(exc)
            self.state.stop_reason = self.state.stop_reason or exc.status
        except Exception as exc:
            self.state.status, self.error = "INTERNAL_ERROR", type(exc).__name__ + ": " + str(exc)
            self.state.stop_reason = self.state.stop_reason or "INTERNAL_ERROR"
        summary = {"run_id": self.state.run_id, "status": self.state.status,
                   "mode": self.mode, "stop_reason": self.state.stop_reason,
                   "reuse": self.reuse,
                   "structural_planned": self.local_count,
                   "structural_tested": sum(c.origin == "structural" for c in self.state.candidates),
                   "winner_origin": next((c.origin for c in self.state.candidates
                                          if c.id == self.state.best_id), "baseline")
                                    if getattr(self, "final_metrics", None) else None,
                   "error": self.error, "best_id": self.state.best_id,
                   "validation_level": getattr(self, "final_validation", "INCONCLUSIVE"),
                   "final_evidence": getattr(self, "final_evidence", None),
                   "adaptive_target_tokens": getattr(self, "soft_limit", None),
                   "setup_status": (self.final_setup["status"] if self.final_setup else
                                    "STA_UNKNOWN" if self.cfg.sta else "DISABLED"),
                   "baseline_setup": self.baseline_setup, "final_setup": self.final_setup,
                   "delay_limit_ps": self.delay_limit,
                   "timing_status": timing_status(self.final_metrics, self.baseline, self.cfg.max_delay_ps)
                   if getattr(self, "final_metrics", None) else "TIMING_UNKNOWN",
                   "baseline_metrics": asdict(self.baseline) if self.baseline else None,
                   "final_metrics": asdict(self.final_metrics)
                   if getattr(self, "final_metrics", None) else None,
                   "candidates": [asdict(c) for c in self.state.candidates],
                   "budget": {**self.budget.summary(), "price_currency": self.cfg.llm.price_currency},
                   "run_dir": str(self.root)}
        report(self.root, summary)
        self.checkpoint("reported")
        return summary


def stop_reason_for_repair(cfg, budget):
    return (budget.remaining() <= 0 or budget.calls >= cfg.budget.max_calls
            or budget.tokens >= cfg.budget.max_tokens
            or (cfg.budget.max_cost is not None and budget.cost_accounted >= cfg.budget.max_cost))


def build_graph(ctx):
    graph = StateGraph(GraphState)
    for name, action in [("prepare", ctx.prepare), ("generate", ctx.generate),
                         ("verify", ctx.verify), ("evaluate", ctx.measure),
                         ("repair", ctx.repair), ("record", ctx.record),
                         ("finalize", ctx.finalize)]:
        graph.add_node(name, action)
    graph.add_edge(START, "prepare")
    graph.add_conditional_edges("prepare", ctx.route_start, ["generate", "finalize"])
    graph.add_conditional_edges("generate", ctx.route_candidate, ["verify", "repair", "record", "evaluate"])
    graph.add_conditional_edges("verify", ctx.route_candidate, ["verify", "repair", "record", "evaluate"])
    graph.add_conditional_edges("repair", ctx.route_candidate, ["verify", "repair", "record", "evaluate"])
    graph.add_edge("evaluate", "record")
    graph.add_conditional_edges("record", ctx.route_start, ["generate", "finalize"])
    graph.add_edge("finalize", END)
    return graph.compile()
