from dataclasses import dataclass, field
from typing import Any


class PipelineError(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class ToolResult:
    status: str
    returncode: int
    seconds: float
    stdout: str
    stderr: str


@dataclass
class DesignProfile:
    top: str
    ports: dict[str, dict[str, Any]]
    sequential: bool
    cell_types: dict[str, int]


@dataclass
class ValidationResult:
    status: str
    message: str
    samples: int = 0
    validation_level: str = "INCONCLUSIVE"
    formal_status: str = "NOT_RUN"


@dataclass
class Metrics:
    area: float
    depth: int
    area_unit: str
    evaluator_id: str
    cells: int


@dataclass
class CandidateRecord:
    id: str
    path: str
    parent_id: str
    status: str = "NEW"
    validation: dict = field(default_factory=dict)
    metrics: dict | None = None
    feedback: str = ""
    repairs: int = 0


@dataclass
class RunState:
    run_id: str
    status: str = "RUNNING"
    stop_reason: str = ""
    candidates: list[CandidateRecord] = field(default_factory=list)
    best_id: str = "baseline"
    no_gain: int = 0
