# Architecture

Status: v0.1 design, implementation pending.

## System boundaries

One optimization Agent operates inside a deterministic LangGraph workflow. The model proposes strategies and complete RTL candidates. Programs own validation, metric extraction, budgets, candidate selection and termination.

| Module | Responsibility |
|---|---|
| Input/configuration | Source set, top, parameters, includes, tool paths and budgets |
| Analysis | Hierarchy, ports, state, clock/reset evidence and optimization hints |
| Baseline | Evaluate immutable original RTL; check the validator against intentional mutations |
| Agent/model adapter | Plan, generate and repair; return response metadata and usage |
| Verification/stimulus | Interface checks, valid stimulus, stable sampling and simulation comparison |
| Evaluation | Fixed Yosys/ABC flow, area coverage checks and logic-depth metrics |
| Search | Candidate history, best feasible version and bounded stopping |
| Budget/runtime/storage | Invocation limits, usage, timeouts, caching and traceable artifacts |
| Reporting | Final revalidation, per-design report and batch summary |

## Workflow

Configuration → preflight → analysis → baseline/self-check → generation → interface/simulation verification → synthesis evaluation → selection → repeat or final revalidation.

Candidate errors may trigger bounded repair. Invalid testbenches, missing metrics and infrastructure errors are separate failures; they must not cause blind RTL rewriting. Every loop checks remaining budgets.

## v0.1 scope

- Combinational and single-clock synchronous designs.
- Explicit clock/reset and sampling contracts.
- Existing testbench preferred; deterministic generation for supported designs.
- Full RTL output and at most one repair per candidate by default.
- Configurable maximum of eight new candidates; optional stop after three consecutive candidates without improvement.
- Independent limits for model invocations, tokens and wall time.
- Area reduction with non-increasing logic depth as the initial conservative selection policy.
- Consistent evaluator identity for the original and every candidate.
- Sequential batch execution and per-design error isolation.

Multi-clock designs, general bidirectional interfaces, black boxes, complete formal proof, STA, complex search and distributed execution are deferred. Unsupported contracts return an explicit status.

## Validation and metric semantics

SIM_PASS means finite tests passed with valid stimulus. It does not mean formal proof. formal_status remains NOT_RUN until a proof backend is implemented and used.

Logic depth is a structural proxy, not a time measurement. Area is valid only with complete mapped-cell coverage and documented library units. A changed synthesis policy receives a different evaluator_id and requires a fresh baseline.

When a candidate is not accepted, preserve the validated original with a NO_IMPROVEMENT result. If the original itself cannot be validated or evaluated, report an error rather than a successful fallback.

## Data contracts

RunConfig, DesignProfile, BaselineRecord, CandidateRecord, ValidationResult, Metrics, RunState and UsageRecord have explicit typed definitions. JSON stores configuration and summaries; JSONL stores events and usage. Large source files, netlists, logs and waveforms live in run directories.

Cache keys include source sets, parameters, tool versions, library and script hashes, testbench seeds and validation assumptions. Missing usage is UNKNOWN; do not claim exact Token enforcement when the endpoint does not provide usage.

## Acceptance gates

1. Original-to-original validation passes and observable output/cycle mutations are rejected.
2. Clock, reset and samples are demonstrably valid.
3. One combinational and one single-clock smoke design complete the real EDA pipeline.
4. Errors, timeouts and exhausted budgets preserve diagnostic artifacts.
5. Failed candidates cannot overwrite the best feasible version.
6. The final candidate passes independent revalidation.
7. Mock model runs are labeled MOCK and excluded from optimization claims.

## Planned runtime

Use one Linux execution environment for Python and EDA, optionally inside WSL. Additional backends can follow after the first verified end-to-end implementation.
