# Architecture

Version v0.2.5. The Agent accepts deterministic proposals, model outputs and explicit replay inputs. See EXP-0030 through EXP-0033.

## Modules

| Files | Responsibility |
|---|---|
| cli.py / config.py / models.py | CLI, typed JSON configuration and explicit results |
| graph.py | LangGraph workflow, run context, final revalidation and doctor |
| analysis.py | Yosys hierarchy, port/state analysis, clock/reset contract checks |
| baseline.py | Original self-comparison and actual output-inversion mutation |
| netlist.py | Canonical mapped connectivity and register feedback traversal |
| structural.py | Infer proposal families from Yosys connectivity, source forms and the verification contract |
| strategy.py | Structural rules, rotation of attempts and parent-relative measurement feedback |
| agent.py / llm.py | Strategy/code prompt, source extraction, endpoint and bounded retries |
| stimulus.py / verification.py | Deterministic TB, normalized VCD and stable sampled comparison |
| evaluation.py | Mapped cell area, complete coverage and register-cut logic depth |
| quality.py | Hierarchical demo metrics, partial-area detection, SAT proof and local estimates |
| sta.py / scripts/audit_sta.py | Measure live or archived mappings, verify round-trip connectivity and record setup slack |
| scripts/select_audited.py | Filter validated results by setup slack and area |
| critical_path.py | Extract the worst path, largest cell delay and peak sink-pin count |
| reuse.py | Check an explicitly selected historical RTL and its source identity |
| search.py | Feasibility, best version and stopping |
| budget.py | Call, token reservation, optional cost cap and wall-time accounting |
| runner.py / storage.py | Process timeouts/cleanup, file hashes, source snapshots, logs and JSON |
| reporting.py | Per-run summary and report |

The planner runs locally. Each model generation or model repair consumes one bounded request before any configured transport retries. Deterministic graph nodes own validation, measurement and selection. State carries stage identifiers; full artifacts live in the run directory. There is no multi-agent service or autonomous shell access for the model.

## Candidate flow

1. Establish input hashes, the baseline, validation contract and optional setup result. A prior supplied to optimize occupies the first candidate slot. Replay processes only the prior.
2. For opted-in single-source designs without defines or include directories, build a bounded list from the original design. Record the family and parameters in structural.json. The model planner switch is independent of this queue.
3. Each structural proposal starts from the baseline. It follows the standard validation, deduplication, timing and final recheck rules. Invalid deterministic proposals bypass language repair. Structural-only runs never call the model. Optimize continues from the best feasible parent subject to the shared budget.
4. The benchmark runner can use an explicit prior map. It marks the batch as portfolio and dispatches listed designs to replay. A missing manifest, wrong top, changed source or inconsistent winner cannot supply a result. There is no automatic discovery of past winners.

| Family | Trigger and rewrite | Required evidence |
|---|---|---|
| shift_order | Unsigned mux network with a power-of-two width. Try reordered logical right shifts. | Simulation and SAT reject a direction or function mismatch. |
| round_increment | Five declared rounding modes and a matching increment pattern. Factor guard and sticky terms and split carry. | SAT for every configured mode. No claim for reserved inputs. |
| split_add_sub | Infer operand order from subtractor pins. Share upper sum and difference logic and preserve the port range. | Simulation and SAT at the configured parameters. |
| strict_digit_mix | Leading high-half comparison and repeated strict trial digits. Reuse borrow with equality excluded and split selected comparisons. | Simulation and SAT including divisor zero. |
| narrow_trial_add | Recognize a widened stored divisor and unused high result bit. Narrow the trial add and optionally save sign information. | Requires a protocol bench. Sampled checks alone cannot prove arbitrary sequential behavior. |

The post-selection script scripts/prove_demo_state.py uses implementation-specific auxiliary outputs to compare states of the four selected sequential pairs. It checks satisfiable assumptions, reset initialization and one-step preservation with a deliberately altered control for each design. EXP-0033 gives the reset and observation contracts. These extra checks do not change the general Agent validation level.

## Planning and feedback

The generate node combines the original RTL operator counts with the best mapped design's register count, area share and depth. Strategies are heuristics. For example, a sequential design with at least two arithmetic operations and at least 60% sequential area is considered for early partial sums. An indexed memory or a dense mux and equality network suggests simplifying storage updates. The planner does not use benchmark identifiers. A requested strategy describes an intent. The model can produce a different structure.

A candidate retains its plan during repair. New candidates favor unused strategies. Excess delay or depth prioritizes parallel logic and register growth prioritizes enable factoring. Each candidate directory includes strategy.json when enabled. The record contains changes relative to its actual parent before promotion. Positive deltas mean increases. Only shared entries of the two truncated top-cell tables are compared. Equal measurements alone cannot establish netlist identity. Set use_strategy to false or pass --no-strategy to remove strategy selection and detailed feedback while keeping the verification gates.

For storage-heavy designs a slow first attempt can move directly from write simplification to occupancy encoding. Repair prompts distinguish mismatches in non-default parameter configurations from protocol failures. The same verification and diagnostic rules apply to both comparison arms.

The arithmetic plans use operator counts and register structure. Sign/magnitude, strict compare/subtract, iterative control and conditional negation hints do not authorize a change in arithmetic semantics or protocol. The model still has to pass all applicable checks. An optional formal_timeout sets the Agent SAT time limit separately from tool_timeout. Both use the remaining wall budget. The live and structural div16 presets use 120 seconds for SAT and 30 for other tools. The final reserve remains a time allowance, not a guarantee of completing a long proof.

### Path feedback

The parser selects the least slack in the maximum-path report. For each recognized output pin it checks instance and cell type against the Verilog re-import. Fanout counts connected cell input pins on that signal, excluding top-level loads. The largest cell delay and the largest fanout may occur at different stages. The path data are diagnostic and are excluded from the final timing equality check. The original netlist identity, slack, period and admission checks still apply.

The first sign/magnitude plan favors a split datapath for a measured path of at least 20 stages. The low sum and difference are evaluated in parallel. A subtraction borrow becomes a no-borrow carry at the upper shared adder. On equal high slices the low difference must be positive, with no borrow. The hint preserves the sign of the first operand on equal signs and clears the sign on a truncated zero sum for opposite signs.

With planning and STA enabled, a smaller candidate at or below original depth but up to 5% over its NLDM limit may receive a diagnostic measurement. It keeps TIMING_RISK, with diagnostic_setup independent of setup. Path hints for a rejected candidate and its parent are labeled separately. Unrecognized path text supplies no hint.

### Prior candidate replay

The replay command requires --from-run. The optimize command accepts it optionally. Check the original top and ordered source-file hashes, prior successful improvement and final validation, then compare the stored winning bytes with the corresponding candidate. Use trusted local archives. These checks cannot authenticate a modified archive. Current parameters, dependencies, library and stimuli govern a fresh run.

A prior candidate consumes the first candidate slot without any model call or repair. The replay command finalizes after this attempt. Optimize continues under the usual budget. A rejected prior has no privileged standing in selection. The run summary and reuse.json record the original run ID, candidate ID and file digest.

## Graph and error boundaries

prepare → generate → verify → evaluate → record → generate/finalize.

Generation and verification errors may enter repair when budgets permit. Invalid TB, uncertain validation, infrastructure failure and timeouts stop blind rewriting. All exits produce a report when the run directory can be created. Batch isolates individual case failures.

Budget exhaustion can still finalize a previously validated design using reserved wall time. Failed final verification or candidate mapping tries another measured candidate, then the original, if inputs and budget still allow it. Candidate mapping failures leave a recheck record.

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
- Produce at least `steps` samples and known binary values on sampled inputs and valid outputs.
- When a protocol defines an output only on certain samples, map that output to a one-bit signal in the TB scope with `output_valid_markers`. Use a driver-side protocol or reference schedule independent of the candidate. The marker must be known, agree between executions, and enable at least one sample. Unlisted outputs remain strict.
- For seed-driven stimuli, use `__SEED__` as an integer placeholder.

Both designs receive the same TB. The parser normalizes scope, width and timescale, merges same-timestamp events and compares inputs as well as outputs at settled sample markers. Constant outputs may be legitimate; no artificial output-toggle requirement is imposed.

## Validation levels

Passing simulation yields SIM_PASS. A changed combinational design additionally needs a Yosys miter proof for FORMAL_PASS. Every partition in formal_input_values must succeed. For case2 the input rnd_mode_i is constrained to 0 through 4. Other combinational benchmarks use all defined binary inputs. Counterexamples permit repair. Missing proof results and timeouts block acceptance. The unmodified fallback skips a tautological proof.

For sequential designs protocol_testbench adds a second independent sampled comparison with at least protocol_steps samples and the same validity markers. All four sequential demo cases require PROTOCOL_PASS. This evidence is finite. The input manifest includes the directed testbench.
 Interface errors, output mismatch, inconclusive samples, compile/runtime errors and timeouts are distinct results. Baseline output mutation must be rejected before optimizing.

Once the reference waveform is valid and both simulations use the same sample times, inputs and output validity windows, a candidate X/Z on a required output is a repairable `CANDIDATE_UNKNOWN`. Unknowns in the reference, missing samples and other testbench contract failures stay inconclusive. Validation records the first differing output with its expected and observed values, inputs and up to four preceding sampled cycles. The repair prompt includes that evidence, the original RTL and the failed candidate.

Final validation uses seed + 1000003. This also changes random inputs in an external TB if it uses `__SEED__`; fixed stimuli are repeated unchanged. Both are finite tests.

### Additional parameter checks

Use parameter_checks to supply integer override dictionaries. Each variant re-elaborates the reference and candidate, builds width-matched automatic stimuli and compares the configured number of samples. A failed check may supply a repair counterexample. The final selection repeats these checks with the independent seed. Only the primary configuration is mapped for scoring. Variant simulations cannot prove arbitrary parameter equivalence. Masked external outputs and constrained input domains require a dedicated contract and are excluded from this generic sweep.

The adder benchmark checks DATA_WIDTH and STG_WIDTH pairs 60/15 and 80/20 alongside 64/16. The stack protocol includes 150 samples with a full-stack reset check.

## Evaluation policy

Evaluator: `mapped_area_depth_v2_nldm_register_cut`.

Yosys reads sources, elaborates/lowers/flattens/optimizes, runs `synth -noabc`, `dfflibmap`, ABC mapping and structural checks. Every mapped cell needs a valid Liberty area. Zero/empty area and unknown cells fail.

A netlist traversal calculates unit cell depth, starting at primary inputs and Liberty sequential outputs. Sequential cells cut feedback paths. Combinational cycles, missing pin directions and unresolved drivers fail. Raw Yosys ltp remains a diagnostic, not the authoritative depth for mapped sequential designs.

Depth is a structural proxy; it does not model pin-to-pin timing arcs, slew, load or parasitics. It is not STA. Area units are explicit configuration; the sample Nangate45 configuration uses um^2.

Evaluator identity includes algorithm version, library hash, area unit, macro/parameter settings and Yosys and explicitly selected ABC versions. Different policies must be re-baselined. Do not combine these numbers with a different evaluator.

### In-loop setup checks

Set sta to an OpenSTA executable name or absolute path in the JSON configuration, or pass --sta to the demo runner. The default is disabled for installations without OpenSTA. sta_period_ns is independent of the existing max_delay_ps estimate. The CLI equivalent is --sta-period-ns. Use an ideal rising-edge or virtual clock with Nangate45 typical.

1. Check the executable and measure the baseline before generating a candidate. A missing tool, unresolved path or diagnostic stops the run.
2. Validate the candidate, map it, and screen by area, depth and NLDM. Skip duplicate netlists. Time surviving candidates against the original, including candidates that could serve as fallbacks.
3. Require nonnegative setup slack and no increase in required period. The same eligibility predicate controls promotion and the area-sorted list of finalists. A failed measurement cannot enter this list. STA_RISK feeds the measured change back to the next generation.
4. Repeat validation, mapping and timing for the chosen output. If setup results drift, record STA_DRIFT and try the next eligible mapping. An original design missing the requested period returns STA_CONSTRAINT_UNMET if no candidate qualifies. The original can still be preserved for inspection.

The JSON report stores setup_status, baseline_setup, final_setup and per-candidate setup. An unmeasured candidate has a null setup. A disabled gate reports DISABLED. Both export and timing consume the run's remaining wall-time allowance. The existing NLDM screen remains independent.

### Independent setup audit

After finalization, scripts/audit_sta.py checks the archived Liberty hash and mapped signatures. Yosys exports flat Verilog, reads it back with the cell library and checks connectivity again. The audit rejects missing reports, warnings and unmatched designs. OpenSTA evaluates the baseline and the unique successful final remap separately. This step leaves the original selection records unchanged.

The demo audit assumes Nangate45 typical, ideal single rising-edge or virtual clock, zero I/O delays, 20 ps input transitions, 2 fF output load and no reset paths. The default 10 ns comparison period can be changed with --period-ns. Period minus worst setup slack includes setup time when the endpoint is a register. Compare that quantity within a pair. Do not equate it with the optimizer's NLDM estimate. Hold, reset recovery, routed parasitics, clock tree effects and multi-corner signoff are outside this audit.

scripts/select_audited.py exports only validated improvements meeting the audit period with no increase in required period. It checks matching baselines and input hashes, compares final RTL to the selected candidate and breaks equal-area ties by setup improvement. It selects among existing run winners. It does not revisit rejected candidates or rerun formal verification.

## Search and persistence

A candidate needs all configured validation checks, complete area coverage, smaller area, non-increasing depth and TIMING_PASS. max_delay_ps overrides the default baseline delay bound. NLDM uses nominal slew and estimated pin loads. Missing arcs make the estimate unknown. Final remapping must reproduce the delay. Incomplete demo area can only be used as a diagnostic. Best-version area is monotonically improved. Exact source duplicates skip repeated tool evaluation; run-local evaluation results are cached. There is no cross-run cache or general automatic resume command.

After mapping, netlist.py traverses from named outputs in deterministic port and pin order. It assigns local driver IDs before walking upstream so register feedback and shared logic are preserved. Constants, ordered bits, cell types, parameters and connections enter a signature scoped to the evaluator. Instance names and internal Yosys bit numbers are ignored. Incomplete or disconnected graphs skip structural deduplication. Pin permutations may yield different signatures.

The workflow records NETLIST_DUPLICATE and duplicate_of, excludes repeated mappings from promotion and final selection, and stops after two consecutive hits on the same representative. A duplicate has already incurred generation, validation and synthesis cost. This rule can save a later call. The signature is an identity check for the mapped structure, not an equivalence proof. Final remapping must reproduce it when available.

Configuration, input hashes, editable source/dependency snapshots, tool checks, candidate attempts and summaries remain inspectable. Large Liberty data stays external with a pinned fetch script and hash.

Default limits: eight candidates, one repair each, eighteen API attempts, 64000 conservatively accounted tokens, 600 seconds including a 60-second final reserve, patience three. Budgets apply per case. Set budget.adaptive to true or pass --adaptive-budget to the live demo to enable an optional early stop. The target is min(max_tokens, clamp(3072 + 16 × baseline cells, 4096, 16384)). A new request is forecast at the ceiling of observed tokens per call. With exact usage and two stagnant completed candidates, stop if the forecast would cross the target. Any prior improvement, recent smaller area or recent failed validation keeps exploration available. Existing stop reasons take priority. Repairs and final verification retain their original hard limits. scripts/replay_budget.py replays observed prefixes with zero retries and complete usage.

Requests reserve UTF-8 input bytes plus max output as a conservative proxy. Missing usage retains that reservation and sets token_budget_not_enforced. Optional dated prices enable cost reservations; failed/unknown requests are not billed as zero. Exact provider billing, prompt overhead and cache discounts can differ; endpoint/account limits remain authoritative.

## Deliberate limits

No sequential equivalence proof, physical signoff, complex protocol synthesis, arbitrary multi-clock support, Pareto search, UI, or distributed execution. A MOCK run can verify the system but never establish LLM effectiveness.
