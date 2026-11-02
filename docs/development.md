# Development History

## Current status

Version: v0.1-design-review  
Status: architecture reviewed; implementation not started.  
Updated: 2026-11-02.

## Current repository tree

```text
README.md
.gitignore
docs/
  architecture.md
  development.md
  experiments.md
```

## Planned implementation tree

```text
pyproject.toml
.env.example
configs/
  default.json
src/rtl_opt/
  __init__.py
  __main__.py
  cli.py
  config.py
  models.py
  graph.py
  analysis.py
  baseline.py
  agent.py
  llm.py
  stimulus.py
  verification.py
  evaluation.py
  search.py
  budget.py
  runner.py
  storage.py
  reporting.py
templates/
benchmarks/smoke/
tests/
runs/                     # Generated, ignored by Git
```

Planned commands: doctor, baseline, optimize and batch. Exact installation and usage instructions will be added after implementation and verification.

## Version history

### v0.1-design-review — 2026-11-02

- Established the single-Agent LangGraph architecture and typed data boundaries.
- Defined supported design contracts and simulation evidence levels.
- Scoped deterministic stimulus, fixed synthesis evaluation, bounded repair and budget accounting.
- Added technical documentation and experiment-record templates.
- Validation: static architecture and documentation review only.
- Experiments: none.
- Known limitations: runtime environment, model endpoint and benchmark inputs are not yet verified.

## Milestones

| Milestone | Deliverable |
|---|---|
| M1 | Tool preflight, baseline and validator self-check |
| M2 | Combinational and single-clock EDA smoke pipelines |
| M3 | Model adapter and single-candidate report |
| M4 | Multi-round feedback, bounded repair and best-version selection |
| M5 | Batch execution, regression and reproducible measurements |

## Future update format

Each release records the version/date, objective, additions/fixes, architecture changes, project-tree changes, verification, known limitations and linked experiment IDs. A design milestone must not be presented as a tested software release.
