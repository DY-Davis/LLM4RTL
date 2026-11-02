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
from .agent import build_prompt, extract_rtl
from .baseline import run_baseline
from .budget import Budget
from .evaluation import evaluate
from .llm import ModelClient
from .models import CandidateRecord, Metrics, PipelineError, RunState
from .reporting import report
from .runner import run_tool
from .search import improves, stop_reason
from .storage import append_json, digest, file_hash, input_manifest, write_json
from .verification import validate


class GraphState(TypedDict):
    stage: str


def doctor(cfg, workdir, timeout=None):
    checks = {}
    for tool, args in [(cfg.yosys, ["-V"]), (cfg.abc, ["-c", "version"]),
                       (cfg.iverilog, ["-V"]), (cfg.vvp, ["-V"])]:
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
    def __init__(self, cfg, command="optimize"):
        self.cfg, self.command = cfg, command
        run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
        self.root = Path(cfg.output_dir) / run_id
        self.root.mkdir(parents=True)
        self.state = RunState(run_id)
        self.budget = Budget(cfg.budget, self.root / "usage.jsonl")
        self.client = ModelClient(cfg.llm, self.budget)
        self.profile = self.baseline = self.baseline_validation = None
        self.best_metrics = None
        self.best_path = cfg.sources[0]
        self.feedback = ""
        self.error = ""
        self.seen = {file_hash(cfg.sources[0])}
        self.cache = {}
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
        write_json(self.root / "config.json", cfg.public_dict())
        write_json(self.root / "manifest.json",
                   {"run_id": run_id, "mode": self.mode, "inputs": self.inputs,
                    "config_hash": digest(cfg.public_dict()), "software_version": "0.1.0",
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

    def sources(self, path):
        return [str(path), *self.cfg.sources[1:]]

    def prepare(self, _):
        checks = doctor(self.cfg, self.root / "doctor", self.timeout)
        write_json(self.root / "doctor.json", checks)
        if any(c["status"] == "ERROR" for c in checks.values()):
            raise PipelineError("TOOL_ERROR", "Required tool unavailable; see doctor.json")
        if self.command == "optimize" and checks["model"]["status"] == "NOT_CONFIGURED":
            raise PipelineError("MODEL_CONFIG_ERROR", "Real model API key not configured")
        self.profile, self.baseline, self.baseline_validation = run_baseline(
            self.cfg, self.root / "baseline", self.timeout)
        self.best_metrics = self.baseline
        if self.command == "baseline":
            self.state.stop_reason = "BASELINE_ONLY"
        self.checkpoint("baseline")
        return {"stage": "baseline"}

    def route_start(self, _):
        reason = self.state.stop_reason or stop_reason(self.state, self.cfg, self.budget)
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
        self.state.candidates.append(record)
        self.last_source = Path(self.best_path).read_text(encoding="utf-8")
        return self._generate(False)

    def repair(self, _):
        self.current.repairs += 1
        path = Path(self.current.path).parent.parent / f"r{self.current.repairs}" / "candidate.v"
        path.parent.mkdir(parents=True)
        self.current.path = str(path)
        return self._generate(True)

    def _generate(self, repair):
        record = self.current
        source = Path(self.best_path).read_text(encoding="utf-8")
        if repair and hasattr(self, "last_source"):
            source = self.last_source
        prompt = build_prompt(self.cfg, self.profile, source, asdict(self.baseline),
                              asdict(self.best_metrics), self.feedback)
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
        result = validate(self.cfg, self.profile, self.sources(record.path),
                          Path(record.path).parent / "validation", self.timeout)
        record.validation = asdict(result)
        record.status, record.feedback = result.status, result.message
        self.feedback = result.message
        if result.status in ("INCONCLUSIVE", "SIM_ERROR", "TIMEOUT", "BUDGET_EXHAUSTED",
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
        if (not self.state.stop_reason and record.status in
                ("RTL_ERROR", "SIM_COMPILE_ERROR", "INTERFACE_ERROR", "MISMATCH", "MODEL_OUTPUT_ERROR")
                and record.repairs < self.cfg.budget.max_repairs
                and not stop_reason_for_repair(self.cfg, self.budget)):
            return "repair"
        return "record"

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
            record.status = "MEASURED"
            if improves(metrics, self.baseline, self.best_metrics):
                self.best_metrics, self.best_path = metrics, record.path
                self.state.best_id = record.id
                record.status = "IMPROVED"
            record.feedback = f"{record.status}: area={metrics.area}, depth={metrics.depth}"
        except PipelineError as exc:
            record.status, record.feedback = exc.status, str(exc)
            if exc.status in ("INPUT_CHANGED", "BUDGET_EXHAUSTED", "TIMEOUT"):
                self.state.stop_reason = exc.status
                if exc.status != "BUDGET_EXHAUSTED":
                    self.error = str(exc)
        self.feedback = record.feedback
        self.checkpoint("evaluate")
        return {"stage": record.status}

    def record(self, _):
        self.state.no_gain = 0 if self.current.status == "IMPROVED" else self.state.no_gain + 1
        write_json(Path(self.current.path).parent.parent / "record.json", self.current)
        self.checkpoint("candidate-complete")
        return {"stage": "record"}

    def finalize(self, _):
        final = self.root / "final"
        final.mkdir(exist_ok=True)
        options = [(c.id, c.path, Metrics(**c.metrics)) for c in self.state.candidates
                   if c.metrics and c.validation.get("status") == "PASS"
                   and c.metrics["area"] < self.baseline.area
                   and c.metrics["depth"] <= self.baseline.depth]
        options.sort(key=lambda x: (x[2].area, x[2].depth))
        options.append(("baseline", self.cfg.sources[0], self.baseline))
        self.final_metrics = None
        self.final_validation = "INCONCLUSIVE"
        for index, (ident, path, expected) in enumerate(options):
            if input_manifest(self.cfg) != self.inputs:
                raise PipelineError("INPUT_CHANGED", "Inputs changed before final revalidation")
            checkdir = final / f"recheck-{index}"
            result = validate(self.cfg, self.profile, self.sources(path), checkdir / "validation",
                              lambda: self.timeout(True), seed=self.cfg.seed + 1000003)
            if result.status != "PASS":
                continue
            measured = evaluate(self.cfg, self.sources(path), checkdir / "evaluation",
                                lambda: self.timeout(True))
            if (measured.evaluator_id != expected.evaluator_id
                    or abs(measured.area - expected.area) > 1e-6
                    or measured.depth != expected.depth):
                continue
            shutil.copyfile(path, final / "optimized.v")
            self.final_metrics = measured
            self.final_validation = result.validation_level
            self.state.best_id = ident
            self.state.status = ("BASELINE_OK" if self.command == "baseline" else
                                 "NO_IMPROVEMENT" if ident == "baseline" else "IMPROVED")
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
                   "error": self.error, "best_id": self.state.best_id,
                   "validation_level": getattr(self, "final_validation", "INCONCLUSIVE"),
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
    return budget.remaining() <= 0 or budget.calls >= cfg.budget.max_calls or budget.tokens >= cfg.budget.max_tokens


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
