# Experiment Results

Updated: 2026-11-02. No experiments have been executed for this implementation. There are no measured optimization gains or quality scores to report.

## Evaluation protocol

For every run, record:

- Experiment ID, implementation version and source/configuration hashes.
- Input design provenance, top, parameters and clock/reset contract.
- Model identity, request parameters, usage and bounded retries.
- Tool versions, Liberty library and evaluator identity.
- Validation level, testbench, seeds and sampling policy.
- Baseline/final area, logic depth and their units.
- Actual timing/slack only when measured by an identified timing backend.
- Candidate counts, failures, wall time, stage durations and estimated cost.
- Final revalidation, stopping reason and artifact locations.

Use identical evaluation policies for original and candidate RTL. Changing the evaluator requires re-baselining. Finite simulation and formal proof are separate evidence levels.

## Experiment index

| ID | Version | Design | Purpose | Status | Artifacts |
|---|---|---|---|---|---|
| — | — | — | No experiment executed | NOT_RUN | — |

## Results and quality scores

| Experiment | Baseline area | Final area | Depth change | Validation | Tokens/time | Quality score |
|---|---|---|---|---|---|---|
| — | — | — | — | NOT_RUN | — | Not evaluated |

Scores require an explicit, versioned scoring policy. Raw improvement percentages are not normalized quality scores. Unknown values remain UNKNOWN; not-run experiments do not receive a zero score.

## Per-experiment template

### EXP-XXXX — Title

1. Purpose and hypothesis.
2. Version, environment and reproducible command.
3. Inputs, constraints, configuration and budgets.
4. Baseline and candidate results.
5. Validation evidence and final recheck.
6. Model usage, failures, retries and runtime.
7. Score definition and calculation, if available.
8. Conclusion, limitations and artifact links.

## Planned comparisons

- Original RTL through a fixed evaluator.
- Single-candidate model rewrite.
- Multi-round feedback under documented budgets.
- Later ablations for context compression, caching and repair policies.

Preserve failed and no-improvement runs. Mock-model pipeline tests are labeled MOCK and do not establish optimization quality.
