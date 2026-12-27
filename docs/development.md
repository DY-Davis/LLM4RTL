# Development History

## Current status

Version **v0.2.5**. Five designs improved with generated structural candidates. Explicit replay of three archived winners brought the combined result to eight local improvements. See [experiments.md](experiments.md) for the controls and timing scope.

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
  structural.py          # Offline generation from the baseline design
  strategy.py            # Structural plans and parent-relative feedback
  agent.py
  llm.py
  stimulus.py
  verification.py
  evaluation.py
  quality.py              # Top-level demo metrics and independent audits
  netlist.py              # Ordered connectivity signatures
  sta.py                  # Setup checks for search, final remapping and offline audits
  critical_path.py        # Mapped path summary and actionable feedback
  reuse.py                # Prior winner and original source checks
  search.py
  budget.py
  runner.py
  storage.py
  reporting.py
scripts/
  benchmark_demo.py       # Pinned inputs, generation and explicit replay map
  prove_demo_state.py     # Selected-pair induction and fault controls
  demo_contracts.py       # Shared simulation, SAT and protocol configuration
  compare_demo.py         # Verify paired live runs and aggregate their ledgers
  replay_repair.py        # Offline initial candidate and one bounded repair
  replay_budget.py        # Historical token prefix replay
  audit_sta.py            # Check paired final and baseline mappings
  select_audited.py       # Export area improvements passing setup checks
  evaluate_quality.py
  fetch_library.py
benchmarks/protocols/
  accu.v  lifo.v  adder64.v  radix2_div.v
benchmarks/smoke/
  comb.v  comb_bad.v  comb_good.v
  seq.v   seq_bad.v   seq_good.v
tests/
  conftest.py
  fixtures/
  test_lifo_protocol.py
  test_quality.py
  test_evaluation.py
  test_pipeline.py
  test_arithmetic_budget.py
  test_critical_path.py
  test_sta.py
  test_setup_gate.py
  test_structural.py
  test_strategy.py
  test_netlist.py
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

### v0.2.5 — 2026-12-27 · Structural candidates and reproducible selection

- Added five opt-in generators and the structural command. The shared graph records origin, parameters, parent and tested count. Historical and deterministic candidates bypass language repair. The ordinary optimize command keeps structural generation disabled by default.
- Corrected early packed-width inference and extended the separate 120 s SAT preset to structural div16. Both checks run again during finalization.
- Added explicit per-case replay to the demo runner. Revalidated the mixed batch, independently audited 16 mappings and checked selected sequential designs with a separate induction script. No general sequential proof capability is assumed.
- EXP-0030 through EXP-0033 cover screening, live behavior, selection, 115 passing tests and additional proofs. Benchmark tuning and dependence on three archived inputs limit generalization.

### v0.2.4 — 2026-12-26 · Path feedback and prior-candidate replay

- Added critical path extraction, parent and candidate feedback, and optional diagnostic measurements of near misses. Timing diagnostics cannot qualify a design for selection.
- Added a split arithmetic strategy and tested its carry and comparison rules. Offline search produced a smaller case3 mapping validated by simulation, SAT, remapping and setup checks.
- Added replay and optimize --from-run for reusing an explicit prior result. EXP-0027 through EXP-0029 cover local search, live behavior and independent replay.

### v0.2.3 — 2026-12-20 · Setup checks during selection

- Integrated OpenSTA into tool checks, baseline measurement, candidate admission and final revalidation. A shared eligibility check prevents previously rejected candidates from reappearing during final selection. Each report distinguishes NLDM estimates from setup checks.
- Extended structural plans for sign selection, strict split comparisons and divisor encoding. Retained the separate SAT budget. Checked invalid settings, timing drift, tool failure, original constraint violations and arithmetic boundaries.
- Compared the enabled and disabled setup gate with identical LIFO candidates. Ran fixed and adaptive live trials on three designs and additional arithmetic trials. EXP-0024 through EXP-0026 separate model output from offline engineering probes.

### v0.2.2 — 2026-12-20 · Repeatability, arithmetic plans and setup audit

- Repeated three planned designs twice before changing the planner. Added five structural hints for arithmetic and iterative control. A separate SAT timeout addresses long proofs without extending simulation timeouts.
- Added opt-in token targets, historical replay and graph tests for early stopping with final revalidation. Fixed budgets remain the default.
- Implemented independent OpenSTA audit and strict offline selection of revalidated demo outputs. The live Agent retains its existing NLDM admission policy.
- EXP-0021 to EXP-0023 document 25 new requests, the div16 proof replay, the counterfactual budget estimate and 17 setup comparisons.

### v0.2.1 — 2026-12-20 · Structural deduplication and targeted feedback

- Added mapped connectivity signatures in netlist.py. The search records the first matching netlist, filters duplicate finalists and terminates repeated identical mappings. Final rechecks compare connectivity alongside the existing metrics.
- Enhanced the storage and pipeline plans. Parameter failures focus repair on select bounds, intermediate widths and extension order. Protocol errors highlight enable and reset holds.
- Added scripts/compare_demo.py and scripts/replay_repair.py. The control disables strategy planning and delta feedback. Both arms share budgets, verification, deduplication and general repair diagnostics.
- EXP-0018 through EXP-0020 cover 70 passing regression tests, 16 paired live runs and one separate live repair. Extra checks cover the three selected designs and repaired adder. Timing remains estimated, sequential verification remains finite and there is only one paired trial per case.

### v0.2.0 — 2026-12-20 · Structural planning and feedback

- The generate node selects from eight structural strategies using RTL operator counts and current mapped metrics. No extra model request is needed. Repair retains the selected strategy. New attempts use the prior outcome and rotate strategies.
- Generation and repair prompts receive the plan. Candidate records, history, Markdown and JSON include strategy identifiers and parent-relative feedback. The --no-strategy benchmark option disables the planner for controls.
- A live pilot exposed a parameter-dependent mismatch in the adder and a reset discrepancy in the stack. Added parameter_checks, per-variant failure evidence and a 150-cycle stack protocol. The equivalent adder fixture keeps the public parameter interface. Historical fixed-width wrapper results are recorded separately.
- EXP-0015 through EXP-0017 cover offline controls, the six-request live pilot and verification of a separate manually corrected variant. New parameter checks were tested offline. Timing remains a pre-layout estimate.

### v0.1.3 — 2026-12-20 · Candidate proof and protocol gates

- The workflow and standalone audit use the same checks. After simulation, combinational rewrites require SAT proof over defined binary inputs. Case2 explicitly covers the five supported modes. A witness can enter repair, while timeouts and incomplete proofs block promotion.
- Four protocol testbenches cover accumulator, stack, pipelined adder and iterative division. Candidate evaluation and final rechecks require the configured protocol. Unchanged combinational fallbacks retain SIM_PASS.
- Added scripts/demo_contracts.py and benchmarks/protocols/. Protocol files enter the input manifest. Evidence and per-partition counts are saved under validation/. See EXP-0014.

### v0.1.2 — 2026-12-20 · Timing-aware selection (EXP-0013)

- The search, audit and final remap share a delay check. Configure max_delay_ps with a finite positive limit. Without it the baseline delay is the limit. Depth must still be no worse and area strictly lower.
- Missing arcs/units produce unknown estimates. TIMING_UNKNOWN and TIMING_RISK prevent candidate promotion. The original is the fallback and its own timing status is reported separately.
- The graph tracks the limit, measured delay and rejection reason. Final remapping rejects metric drift. The evaluator ID now includes v2 NLDM semantics.

### v0.1.1 — 2026-12-20 · Demo metric parsing (EXP-0012)

- Parse the requested top and prefer its hierarchy total. Ignore resolved module placeholders only when the hierarchy total exists.
- Preserve partial sums and unknown cell names separately. Only complete demo data may contribute to cross-flow comparisons. Main mapped area remains authoritative.
- The manifest now uses the package version.

### Candidate waveform classification and repair feedback

- Separate repairable candidate X/Z from inconclusive reference or testbench results. Repair prompts receive original RTL, failed RTL and a bounded counterexample timeline.
- Regression covers repair routing for a candidate X, candidate Z in a valid window, and strict handling of unknown values on the reference.

### Memory clock checking

- Clock checks now skip explicitly disabled Yosys memory clock ports when checking clock identity and polarity. Enabled ports still reject a different clock or edge. This allows case6 candidates with asynchronous memory reads to reach simulation.

### Numbered demo layout — 2026-11-21

- Switched the local opti_demo checkout to `f6380d5996c515b34ae791de821a6c04987f6cec`. The runner recognizes both supported revisions and accepts numbered case IDs or the existing semantic aliases (for example, `case5` or `accu`).
- The summary records the upstream case ID and the exact source and stimulus paths, in addition to the revision and hashes. Both layouts use the same stimulus adapters, directed mutations and evaluator.

### Benchmark integration — 2026-11-19

- Added a reproducible runner for the eight opti_demo designs. It preserves upstream RTL, adapts external stimulus, and records analysis, standalone synthesis, self comparison, equivalent control, and directed mutation separately.
- Added opt-in output validity markers for protocol-defined output windows; strict known-value checking remains the default. External seeded stimulus now gets a distinct final-check seed.
- Final candidate resynthesis failure now records its cause and tries the next option. Tool probe timeouts now fail readiness checks.
- See [experiments.md](experiments.md) for measured results and the live experiment precondition.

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
| M3: model adapter and single-candidate reporting | Verified with saved live requests |
| M4: multi-round repair, budgets and best-version selection | Verified with fixture model |
| M5: batch execution and regression | Smoke suite and eight pinned cases verified |

Next steps include repeated paired trials, unseen designs, stronger arithmetic strategies and constrained static timing analysis.

## Update convention

Future releases record the version/date, objectives, changes, architecture/project-tree differences, verification, known limitations and linked experiment IDs. Historical results and previous release claims remain unchanged.
