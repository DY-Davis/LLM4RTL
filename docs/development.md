# Development History

## Current status

Version: **v0.1.0**. Updated: 2026-11-02.

Implemented and smoke-tested with real EDA tools and a fixture model. Live DeepSeek requests have not been executed; that adapter is covered by mocked HTTP response/retry tests.

## Architecture

See [architecture.md](architecture.md) for module contracts, graph flow, validation levels and limits. One Agent is orchestrated by LangGraph; verification, synthesis, selection and budgets remain deterministic.

## Actual project tree

```text
README.md
pyproject.toml
requirements.lock.txt
.env.example
.gitignore
.gitattributes
configs/
  smoke_comb.json
  smoke_seq.json
  deepseek.example.json
src/rtl_opt/
  __init__.py
  __main__.py
  models.py
  config.py
  cli.py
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
scripts/
  fetch_library.py
benchmarks/smoke/
  comb.v  comb_bad.v  comb_good.v
  seq.v   seq_bad.v   seq_good.v
tests/
  conftest.py
  test_evaluation.py
  test_pipeline.py
  test_search_budget.py
  test_verification.py
docs/
  architecture.md
  development.md
  experiments.md
third_party/               # Ignored: fetched library, provenance and optional wheels
runs/                      # Ignored: configuration, logs, source snapshots and results
```

Prompts are currently defined in agent.py rather than a separate template subsystem. There is no general resume command or cross-run result cache.

## Version history

### v0.1.0 — 2026-11-02

**Implemented**

- doctor, baseline, optimize and sequential batch CLI commands.
- Typed JSON configuration, integer parameter/macros/includes and explicit clock/reset contracts.
- Original RTL self-validation plus actual output-inversion mutation rejection.
- Deterministic boundary/random stimulus, wide inputs and valid initialized clocks/resets.
- VCD normalization and stable sampling; explicit TB failures do not downgrade validation.
- Fixed Yosys/ABC synthesis including flip-flop mapping and complete Liberty area coverage.
- Register-cut mapped cell depth, with Yosys ltp retained as diagnostic output.
- Complete-source generation, bounded repairs, exact-source deduplication, best feasible selection and final revalidation.
- DeepSeek-compatible HTTPS adapter, bounded transient retries and usage/error ledger.
- Per-case request/Token/time and optional dated-price cost limits.
- Source/dependency snapshots, manifest, JSONL events, phase checkpoint and reports.
- Pinned standard-cell download with integrity verification; tested Python dependency snapshot.

**Validation**

- 31 tests passed with real Yosys/Icarus integration on Ubuntu 24.04 / Python 3.12.3.
- Versions: Yosys 0.33, Icarus/vvp 12.0, LangGraph 1.2.19, pyvcd 0.4.2.
- Covered mismatch/repair, cycle offset, interface signedness, reset polarity, multi-clock rejection, wide data, invalid TB, uninitialized clock, Unicode/spaces/ampersands, process timeout, request retry, unknown usage, cost cap, call limits, batch isolation and final recheck.
- doctor and baseline CLI verified; two-design batch artifacts recorded in EXP-0002.
- No paid model calls and no claimed LLM effectiveness result.

**Experiments**: [EXP-0001 and EXP-0002](experiments.md).

**Limitations**

Finite simulation only; no formal proof or STA. Complex protocols, generic multi-clock/inout/latch/black-box support, global batch scheduling, arbitrary-node resume and distributed execution are deferred. Known usage is recorded exactly as reported; absent usage retains a conservative reservation and is explicitly marked uncertain.

### v0.1-design-review — 2026-11-02

Architecture and repository documentation were reviewed before implementation. No engineering tests had been run at that point.

## Milestones and next steps

| Milestone | Status |
|---|---|
| M1: tool preflight, baseline and mutation self-check | Implemented and verified |
| M2: combinational and single-clock EDA smoke pipelines | Implemented and verified |
| M3: model adapter and single-candidate reporting | Implemented; live endpoint validation pending |
| M4: multi-round repair, budgets and best-version selection | Verified with fixture model |
| M5: batch execution and regression | Verified on smoke inputs; broader input coverage pending |

Next: configure the actual model endpoint and budget, run measured live-model comparisons, expand unseen-design coverage, then consider formal and STA backends.

## Update convention

Future releases record the version/date, objectives, changes, architecture/project-tree differences, verification, known limitations and linked experiment IDs. Historical results and previous release claims remain unchanged.
