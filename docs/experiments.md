# Experiment Results

Updated: 2026-11-02. Implementation version: v0.1.0.

**No live-model optimization experiment has been performed.** All model responses below come from authored fixture files; verification and synthesis are real. No paid endpoint requests were made.

## Evaluation protocol

Fixed Yosys 0.33 / ABC mapping, Icarus/vvp 12.0, Python 3.12.3, LangGraph 1.2.19 and pyvcd 0.4.2 on Ubuntu 24.04. Exact Python dependencies are in requirements.lock.txt.

Nangate45 typical Liberty is fetched from OpenROAD-flow-scripts commit 202c7fccbce32e86db899c54b0a0f0484f869cc3. SHA-256: 8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1. Original license text stays in the fetched file.

Evaluator: mapped_area_depth_v1_register_cut; area in um^2, depth in unit combinational cells, cut at Liberty sequential outputs. Not STA or formal proof.

## Experiment index

| ID | Purpose | Mode | Result |
|---|---|---|---|
| EXP-0001 | Regression and real EDA integration | Test suite | 31 passed in 48.82 s |
| EXP-0002 | End-to-end two-design CLI batch | MOCK + real EDA | Both completed and final-revalidated |

## EXP-0001 — Regression

Command: `python -m pytest -q --tb=short --junitxml=runs/v0.1-regression.xml`. Local JUnit artifact: `runs/v0.1-regression.xml`. All 31 tests passed without skips in the verified Linux environment. Tests use temporary directories and independent fake HTTP responses; no live-model calls.

Coverage: original/mutant comparisons, cycle offsets, signed interface changes, explicit reset polarity, multiple-clock rejection, 80-bit input stimulus, invalid TB, uninitialized clocks, Unicode/space/ampersand paths, process timeout, retry billing, unknown usage, monetary reservation, call-cap fallback, combinational-cycle detection, batch isolation and final recheck.

## EXP-0002 — Offline model plus real EDA

Command: `python -m rtl_opt batch --configs configs/smoke_comb.json configs/smoke_seq.json --output runs/v0.1-smoke-summary.json`. Source hashes and configuration snapshots are in each manifest. Automatic stimulus: 64 samples, seed 7; final recheck seed 1000010.

Fixture sequence deliberately supplies an incorrect candidate followed by a corrected candidate. It tests rejection and bounded repair, not model intelligence.

| Design | Status | Baseline area | Final area | Area gain | Depth | Calls to fixture model | Wall time |
|---|---|---:|---:|---:|---|---:|---:|
| comb | IMPROVED | 65.170 | 54.530 | 16.33% | 10 → 9 | 4 | 7.25 s |
| seq | NO_IMPROVEMENT | 94.962 | 94.962 | 0.00% | 10 → 10 | 3 | 17.68 s |

Both final results are SIM_PASS; formal_status is NOT_RUN. The sequential fixture is structurally equivalent but provides no accepted improvement; the original is retained.

The area reduction above measures a hand-authored source transformation processed by the fixed synthesis flow. It must not be attributed to an LLM or generalized beyond these inputs.

Actual model Tokens and monetary cost are not measured for MOCK. tokens_accounted in the run summaries is the conservative reservation proxy, not a measured API Token count. Wall times include preparation, baseline, mutations, candidates and final verification; resource contention can change them.

### Local artifact IDs

- `20261102T121830Z-3251f106`: `runs/20261102T121830Z-3251f106/report.md` and `summary.json`.
- `20261102T121837Z-71b01f90`: `runs/20261102T121837Z-71b01f90/report.md` and `summary.json`.

Raw run directories are intentionally ignored by Git. Reproduce them using the pinned inputs, dependency snapshot and commands above.

## Quality scores

No external or normalized quality score has been assigned. Area/depth changes are raw measurements; unmeasured values remain UNKNOWN rather than zero. No formal correctness or physical timing score is inferred.

## Subsequent experiment template

Record ID/date, implementation commit and dirty state, hypothesis/control, design provenance and hashes, model identity/settings, tools/library/evaluator, clock/reset/sampling, budgets/seeds, command, all failures/retries, baseline/final results, final revalidation and artifact path. Any score requires an explicit versioned formula and source.

Next planned experiment: actual endpoint configuration and budget-controlled live-model single-round versus multi-round comparison.
