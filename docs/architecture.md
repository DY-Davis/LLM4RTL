# Architecture

Version: v0.1.0 implementation. Real EDA smoke tests pass with an offline fixture model; no live model effectiveness claim is made.

## Modules

| Files | Responsibility |
|---|---|
| cli.py / config.py / models.py | CLI, typed JSON configuration and explicit results |
| graph.py | LangGraph workflow, run context, final revalidation and doctor |
| analysis.py | Yosys hierarchy, port/state analysis, clock/reset contract checks |
| baseline.py | Original self-comparison and actual output-inversion mutation |
| agent.py / llm.py | Strategy/code prompt, source extraction, endpoint and bounded retries |
| stimulus.py / verification.py | Deterministic TB, normalized VCD and stable sampled comparison |
| evaluation.py | Mapped cell area, complete coverage and register-cut logic depth |
| search.py | Feasibility, best version and stopping |
| budget.py | Call, token reservation, optional cost cap and wall-time accounting |
| runner.py / storage.py | Process timeouts/cleanup, file hashes, source snapshots, logs and JSON |
| reporting.py | Per-run summary and report |

A single Agent plans and rewrites in one bounded request. Deterministic graph nodes own validation, measurement and selection. State carries stage identifiers; full artifacts live in the run directory. There is no multi-agent service or autonomous shell access for the model.

## Graph and error boundaries

prepare → generate → verify → evaluate → record → generate/finalize.

Generation and verification errors may enter repair when budgets permit. Invalid TB, uncertain validation, infrastructure failure and timeouts stop blind rewriting. All exits produce a report when the run directory can be created. Batch isolates individual case failures.

Budget exhaustion can still finalize a previously validated design using reserved wall time. Final validation failure tries another measured candidate, then the original; if none validate, no successful RTL artifact is claimed.

## Inputs and contract

The first source contains the editable top. Other sources, includes, parameters, macros and evaluation inputs are fixed. The top is explicit. Port names/directions/width/signedness, reset and cycle behavior must remain unchanged.

Automatic stimulus covers supported combinational or single-clock/reset designs. Clock and reset must be explicit for stateful automatic generation; derived/multiple clocks, inout, latches and uncertain initialization are rejected or require configuration.

The generator initializes all inputs and clocks, asserts/releases reset, combines boundary vectors with independent seeded wide random vectors, then samples after a stable interval. Per-input widths are not limited to 32 bits.

## External testbench contract

An explicit TB is authoritative: compile, simulation or sampling failure never triggers a silent replacement.

- Set `testbench` and optionally `tb_module` (default `tb`).
- Instantiate the design as `dut` under that module.
- Include `$dumpfile("__VCD__"); $dumpvars(0, tb);` (replace tb with your module).
- Declare one-bit `__sample` and `__done`, initialized to zero.
- Pulse `__sample` high at stable sampling points, then low at a later timestamp.
- For sequential designs, each sample follows a new active clock edge.
- Assert and release configured reset before sampling. End with `__done = 1` and normal completion.
- Produce at least `steps` samples and known binary values on all sampled ports.

Both designs receive the same TB. The parser normalizes scope, width and timescale, merges same-timestamp events and compares inputs as well as outputs at settled sample markers. Constant outputs may be legitimate; no artificial output-toggle requirement is imposed.

## Validation levels

PASS maps to SIM_PASS; formal_status is NOT_RUN. Interface errors, output mismatch, inconclusive samples, compile/runtime errors and timeouts are distinct results. Baseline output mutation must be rejected before optimizing.

Final generated-TB validation uses seed + 1000003. This provides another finite test, not proof. External fixed TB is re-executed unchanged, so it does not add independent coverage.

## Evaluation policy

Evaluator: `mapped_area_depth_v1_register_cut`.

Yosys reads sources, elaborates/lowers/flattens/optimizes, runs `synth -noabc`, `dfflibmap`, ABC mapping and structural checks. Every mapped cell needs a valid Liberty area. Zero/empty area and unknown cells fail.

A netlist traversal calculates unit cell depth, starting at primary inputs and Liberty sequential outputs. Sequential cells cut feedback paths. Combinational cycles, missing pin directions and unresolved drivers fail. Raw Yosys ltp remains a diagnostic, not the authoritative depth for mapped sequential designs.

Depth is a structural proxy; it does not model pin-to-pin timing arcs, slew, load or parasitics. It is not STA. Area units are explicit configuration; the sample Nangate45 configuration uses um^2.

Evaluator identity includes algorithm version, library hash, area unit, macro/parameter settings and Yosys and explicitly selected ABC versions. Different policies must be re-baselined. Do not combine these numbers with a different evaluator.

## Search and persistence

A candidate is accepted only after valid finite simulation, complete measurement, area reduction and non-increasing baseline depth. Best-version area is monotonically improved. Exact source duplicates skip repeated tool evaluation; run-local evaluation results are cached. There is no cross-run cache or general automatic resume command in v0.1.

Configuration, input hashes, editable source/dependency snapshots, tool checks, candidate attempts and summaries remain inspectable. Large Liberty data stays external with a pinned fetch script and hash.

Default limits: eight candidates, one repair each, eighteen API attempts, 64000 conservatively accounted tokens, 600 seconds including a 60-second final reserve, patience three. Batch budgets apply per case; there is no global adaptive scheduler yet.

Requests reserve UTF-8 input bytes plus max output as a conservative proxy. Missing usage retains that reservation and sets token_budget_not_enforced. Optional dated prices enable cost reservations; failed/unknown requests are not billed as zero. Exact provider billing, prompt overhead and cache discounts can differ; endpoint/account limits remain authoritative.

## Deliberate limits

No full formal proof, STA, complex protocol synthesis, arbitrary multi-clock support, Pareto search, UI, distributed execution or automated live-model benchmarking. A MOCK run can verify the system but never establish LLM effectiveness.
