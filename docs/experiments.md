# Experiment Results

Versioned records for offline and live experiments. All v0.1.1–v0.1.3 checks below use local tools and no live API calls.

## Evaluation protocol

Fixed Yosys 0.33 / ABC mapping, Icarus/vvp 12.0, Python 3.12.3, LangGraph 1.2.19 and pyvcd 0.4.2 on Ubuntu 24.04. Exact Python dependencies are in requirements.lock.txt.

Nangate45 typical Liberty is fetched from OpenROAD-flow-scripts commit 202c7fccbce32e86db899c54b0a0f0484f869cc3. SHA-256: 8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1. Original license text stays in the fetched file.

Historical evaluator through v0.1.1: mapped_area_depth_v1_register_cut; area in um^2, depth in unit combinational cells, cut at Liberty sequential outputs. Not STA or formal proof.

## Experiment index

| ID | Purpose | Mode | Result |
|---|---|---|---|
| EXP-0033 | Regression and supplementary proofs | Pytest, SAT and Icarus | 115 tests passed, 52 width partitions proven, six state relations preserved, four mutants rejected. |
| EXP-0032 | Independent eight-design batch | Structural + explicit replay + STA | 5 generated and 3 replayed improvements. Area sum fell 11.22%. |
| EXP-0031 | Model after a structural winner | DeepSeek | 2 requests, 5028 tokens, no incremental win. |
| EXP-0030 | Structural screening and automatic generation | Local EDA | 5 of 8 designs improved from their original RTL with no prior and zero calls. |
| EXP-0029 | Prior winner replay and validation | CLI replay + EDA | All four prior selections passed, zero model calls. 103 tests passed. |
| EXP-0028 | Path feedback and two model trials | DeepSeek + controlled replay | Both live runs retained the original. The offline control verified path propagation. |
| EXP-0027 | Hybrid sign/magnitude datapath | Local search + EDA | Case3 area decreased 11.21%. SAT passed at 14 widths. |
| EXP-0026 | Live arithmetic plans and offline RTL probes | DeepSeek + local EDA | Checked strict subtraction width, sign logic, iterative controls and split zero detection. |
| EXP-0025 | Matched live token budgets | DeepSeek + OpenSTA | 9 vs 7 requests, 21,918 vs 16,087 tokens. Both retained all three originals. |
| EXP-0024 | In-loop setup gate | Offline replay + real EDA | Rejected the LIFO setup regression during search and revalidated the smaller safe design. 96 tests passed. |
| EXP-0023 | Paired pre-layout setup audit | OpenSTA + Yosys | 17 measured pairs, two slight regressions. Strict selection exported three designs. |
| EXP-0022 | Arithmetic hints, SAT time and budget | Live + replay | No new area winner. A longer proof confirmed equivalence. Replay projected 4 fewer requests. |
| EXP-0021 | Stability of observed gains | Live | Three trials per design including EXP-0019. Area gains in 2/3, 3/3 and 3/3 trials. |
| EXP-0020 | Independent adder repair and held-out checks | Live repair + local EDA | One repair accepted. All four outputs passed additional checks. |
| EXP-0019 | Paired eight-design comparison | Live model | Planning on 3/8 improved, off 0/8 |
| EXP-0018 | Structural deduplication | Regression | 70 passed, zero skips |
| EXP-0017 | Parameter and reset replay | Offline EDA | Original parameter mismatch detected. Corrected adder passed and retained 14.99% lower area. |
| EXP-0016 | Planned generation for two sequential designs | Live model | Six calls. Adder gained at default width only. Stack retained baseline. |
| EXP-0015 | Strategy selection and controls | Mock and real EDA | Both settings passed both cases. 65 regression tests passed. |
| EXP-0014 | Candidate proof and protocol gates | Local EDA | Eight equivalent controls passed, eight mutations were detected and 0/8 archived model candidates improved. |
| EXP-0013 | Timing-aware selection | Local EDA | 26 tests passed and the slower case6 candidate was rejected. |
| EXP-0012 | Demo metric parsing | Local EDA | Four complete and four partial demo areas identified. |
| EXP-0011 | Repair feedback | Live repair | 3 passed, no accepted gain |
| EXP-0010 | Pointer repair | Handwritten | Protocol passed |
| EXP-0009 | Clock recheck | Replay | Reached simulation |
| EXP-0008 | Retest reply format and completion on case3 and case8 | REAL_MODEL | All 3 replies finished normally and reached simulation; case8 also completed mapping |
| EXP-0007 | Rebaseline the numbered opti_demo layout | EDA, MOCK and REAL_MODEL | 8 baselines reproduced, 8 Mock checks passed; 3 live candidates verified and mapped |
| EXP-0006 | Barrel shifter with thinking disabled | REAL_MODEL | Candidate passed all 2,048 vectors and was mapped; no area or depth change |
| EXP-0005 | Single-request barrel shifter pilot | REAL_MODEL | Live endpoint reached; response did not finish normally and original passed revalidation |
| EXP-0004 | Eight opti_demo optimization workflows | MOCK + real EDA | 8 workflow checks passed; 6 retained the original and 2 selected a fixture |
| EXP-0003 | Eight opti_demo reference designs | EDA only | 8 baselines reproduced, 8 equivalent controls passed, 8 directed mutations rejected |
| EXP-0002 | End-to-end two-design CLI batch | MOCK + real EDA | Both completed and final-revalidated |
| EXP-0001 | Regression and real EDA integration | Test suite | 31 passed in 48.82 s |

## EXP-0030 — v0.2.5 · 2026-12-27 · Structural search

Local development tree based on 75bdec4. Demo f6380d5996c515b34ae791de821a6c04987f6cec, original sources, adapted external stimuli, the existing reset and validity rules, Yosys 0.33, ABC, Nangate45 typical and OpenSTA at 10 ns. The runs use the same constraints as EXP-0029. The known examples informed the proposal order. These results measure performance on the development set.

Exploration in runs/v025-review used mapped area, depth, estimated delay and setup period to screen candidates. The passing counts are preselection only. The barrel sweep kept 16/48, rounding 4/32 and the iterative divider 25/54. The strict divider had 0/24 in the first pass, 2/144 with mixed stages and 1/70 in refinement. These counts can include identical netlists. The sign/magnitude family builds on EXP-0027. An early case3 proposal timed out in simulation because of early width inference. Reusing the header range fixed it. No tool timeout was treated as a pass.

Run `python scripts/benchmark_demo.py structural --structural-candidates 1 --sta "$STA" --out runs/v025-final` with STA set to the OpenSTA executable. Cases 1, 2, 3, 4 and 8 each generated one candidate, validated it and selected it again on final recheck. The selected parameters were stage order 2/0/1, increment split 2, arithmetic split 14, borrow at digits 0 and 8 with a split comparison at 5, and an 8-bit trial word with saved sign XOR. Cases 5–7 returned NO_STRUCTURAL_MATCH and passed revalidation of their originals. No model calls or prior candidates. The three-candidate pilot runs are in runs/v025-round-shift and runs/v025-target.

## EXP-0031 — v0.2.5 · 2026-12-27 · Hybrid model behavior

Live-single, one structural slot, one model slot, deepseek-flash, thinking disabled, 4096 output-token ceiling, no transport retry or repair. In runs/v025-hybrid both prompts used the accepted c001 as parent. On case3 the response was a duplicate (2161 tokens). On case8 the model candidate exceeded the original required period by 273.665 ps and received STA_RISK (2867 tokens). Both runs selected the earlier structural candidate. Two calls consumed 5028 reported tokens. No price was configured. No additional area reduction is attributable to these calls.

## EXP-0032 — v0.2.5 · 2026-12-27 · Combined selection

The second eight-design run used freshly generated structural candidates and explicitly selected EXP-0029 run directories for cases 5–7. Relative paths in priors.json resolve from that file. Each replay checked input hashes and performed the current validation, mapping and final rechecks. Both batches used zero API calls. The table reports the second batch. Area is in µm². Delays and required periods are in ps.

| Case | Origin | Area before → after | Reduction | Depth | NLDM before → after | OpenSTA before → after | Final samples + protocol |
|---|---|---|---:|---|---|---|---|
| 1 | Generated | 39.368 → 38.570 | 2.03% | 4 → 4 | 237.54 → 237.54 | 188.467 → 188.466 | 2048 + SAT |
| 2 | Generated | 90.174 → 87.780 | 2.65% | 12 → 12 | 943.51 → 875.98 | 947.957 → 891.257 | 2000 + 5 SAT modes |
| 3 | Generated | 455.392 → 404.320 | 11.21% | 33 → 29 | 1872.22 → 1773.69 | 1402.116 → 1356.885 | 2000 + SAT |
| 4 | Generated | 806.778 → 734.958 | 8.90% | 82 → 79 | 4618.21 → 4573.98 | 3475.039 → 3463.295 | 2000 + SAT |
| 5 | Replay | 153.748 → 152.684 | 0.69% | 11 → 11 | 616.45 → 616.45 | 627.276 → 627.276 | 800 + 24 |
| 6 | Replay | 237.272 → 217.322 | 8.41% | 5 → 5 | 379.29 → 358.74 | 481.921 → 469.647 | 320 + 150 |
| 7 | Replay | 2430.708 → 2063.362 | 15.11% | 18 → 17 | 1059.57 → 964.11 | 934.392 → 809.879 | 200 + 24 |
| 8 | Generated | 439.964 → 432.250 | 1.75% | 13 → 13 | 736.30 → 684.53 | 687.844 → 657.122 | 600 + 87 |

The arithmetic mean of per-design reductions is 6.35%. Summing areas gives 4653.404 → 4131.246 µm², a reduction of 11.22%. Case7 accounts for 367.346 of the 522.158 µm² saved. Independent replay of OpenSTA on the 16 mapped netlists confirmed all eight pairs. Treat the 0.001 ps delta on case1 as effectively unchanged. The ideal-clock setup filter excludes routing and physical signoff. No external score or unseen-design success rate follows from this table.

```bash
python scripts/benchmark_demo.py structural --sta "$STA" --structural-candidates 1 --prior-map runs/v025-review/priors.json --out runs/v025-portfolio
python scripts/audit_sta.py runs/v025-portfolio --sta "$STA" --out runs/v025-review/audit
python scripts/select_audited.py runs/v025-portfolio --audit runs/v025-review/audit/summary.json --out runs/v025-review/selected
python scripts/prove_demo_state.py runs/v025-review/selected runs/v025-review/state-proof
```

Use new output directories for repeated exports and proofs. The local archive runs/v025-review/LLM4RTL-v0.2.5-results.zip includes selected RTL, portable replay inputs, evidence and checksums.

## EXP-0033 — v0.2.5 · 2026-12-27 · Independent checks

- Full regression in WSL passed 115 tests. The renamed mux example tested hybrid parent selection. A left-shifting negative control with compatible ports failed comparison and retained the baseline without model repair.
- Width sweep in runs/v025-review/widths/results.json. Case2 passed DAT_WIDTH 2, 3, 4, 8, 16, 24 and 32 for each legal mode 0–4. Case3 passed N 2, 3, 4, 8, 12, 15, 16, 17, 20, 24, 28, 31, 32, 33, 40, 48 and 64. All 52 SAT partitions passed. Reserved rounding inputs are outside the contract.
- Case8 compared both outputs for 131072 combinations of sign, dividend and divisor including zero, with busy, hold, backpressure and release cycles plus 10000 random control cycles with resets. The 1451793 checked cycles passed. Evidence is in runs/v025-review/exhaustive/evidence.json.
- scripts/prove_demo_state.py performed separate SAT initialization and one-step induction checks on six specific pairs. Both premise sets were satisfiable for each pair. Four deliberately modified controls passed initialization and failed preservation. A failing inductive step rejects the proposed relation and does not by itself establish a reachable counterexample.
- For cases 5 and 7, async2sync models reset at clock boundaries. The relations compare accumulator count and staged partial sums respectively. Case7 passed 64/16, 60/15 and 80/20 widths. Case6 starts with enabled reset then an enabled non-reset edge because FULL is initially unassigned. It checks flags, live stack words and valid or held read data, masking unspecified data. Case8 starts with reset and compares the active divisor encoding, sign information and datapath/control state. These checks cover defined sampled inputs and their stated reset contracts. They depend on the exact internal signals of these pairs. The generic Agent still reports PROTOCOL_PASS for sequential outputs.

## EXP-0027 — v0.2.4 · 2026-12-26 · Structured arithmetic search

Local development tree based on 75bdec4, demo f6380d5. The exploration began on the v0.2.3 evaluator. Independent replay used v0.2.4. Same Nangate45 typical, Yosys, ABC, 10 ns ideal clock and constraints as EXP-0023. Area in µm² and delays in ps. No model requests were used for this search.

The earlier lsb_18 candidate missed the NLDM bound by 9.93 ps. Independent OpenSTA found a path from b[31] to c[30] with a required period of 1699.827 ps, 297.711 ps slower than the original. One XOR drove 31 sink pins and contributed 549.818 ps. This motivated computing the low add and subtract in parallel and sharing the high adder.

Under runs/v024-review, screen.py swept 112 cut, comparison and sign combinations. Eight satisfied the structural and NLDM screens, zero met the setup non-regression requirement. hybrid.py swept 144 additional combinations. Of these, 55 passed the initial screens and 27 also passed setup. These were mapping experiments. Only two shortlisted sources proceeded to simulation and formal validation in the pilot. The pilot separated the declaration of an uninitialized wire for Icarus compatibility. The final winner's connectivity signature matched its screened version.

    python runs/v024-review/screen.py
    python runs/v024-review/hybrid.py
    python runs/v024-review/validate.py new-pilot k14_j1_s1 k12_j1_s5

| Mapping | Area | Depth | NLDM | Required period |
|---|---:|---:|---:|---:|
| Original | 455.392 | 33 | 1872.22 | 1402.116 |
| k14_j1_s1 | 404.320 | 29 | 1773.69 | 1356.885 |
| k12_j1_s5 | 416.556 | 30 | 1714.45 | 1339.674 |

Both validated candidates passed the constraints. The selected design minimized area. The 14-bit low slice computes sum and difference in parallel. The selected carry or inverted borrow drives the shared upper slice. The comparison reuses the lower difference for equal high slices. This result reduces area by 11.21% and required period by 3.23%. The 32-bit default passed 2,000 samples, SAT and independent remapping. Extra SAT runs at N = 2, 3, 4, 8, 14, 15, 16, 17, 24, 31, 33, 48, 64 all passed. Artifacts are in pilot/widths.json and pilot/runs. These checks cover the listed widths.

## EXP-0028 — v0.2.4 · 2026-12-26 · Path feedback and live generation

Two successive versions of the prompt were evaluated on case3. Both used the original input without a prior RTL. The second version added a low-slice code example and diagnostic timing for near misses. Run the following command with the corresponding code snapshot, a fresh output directory and credentials in the configured environment.

    python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 --sta ~/.local/share/llm4rtl/opensta-local/usr/bin/sta --case case3 --out runs/v024-structured

| Directory under runs | Requests | Tokens | Outcome |
|---|---:|---:|---|
| v024-live | 3 | 5,628 | Full-width candidate passed SAT but exceeded NLDM by 6.49 ps. Next was larger. Last mismatched. |
| v024-structured | 3 | 6,543 | Repaired split implementation passed 2,000 samples but failed SAT. Final attempt mismatched. |

The request ledgers reconcile to 12,171 tokens. The first prompt in each run contained the baseline b[1] to c[31] path and the 33 mapped stages. Neither live trial reproduced the offline gain. In the second run the repaired sign expression mishandled a truncated zero sum. SAT found the input pair 0x10600000 and 0xEFA00000. A single run per version cannot measure prompt effectiveness.

A separate controlled test used the archived lsb_18 RTL followed by k14_j1_s1. The first remained TIMING_RISK with null admission setup. The next prompt contained its diagnostic path and the 31-pin fanout. Reusing the winner in a follow-on run changed the parent hint to a[1] through c[31] with 27 mapped stages. A worse offline response could not displace that winner. See runs/v024-review/feedback.json.

## EXP-0029 — v0.2.4 · 2026-12-26 · Revalidation and regression

Run python -m rtl_opt replay --config CONFIG --from-run RUN_DIR for each prior winner. The helper runs/v024-review/replay.py uses the EXP-0027 pilot and the three selections from EXP-0023. Every replay executed the current validation, mapping and setup policy with zero model requests. Byte comparisons against prior outputs passed.

| Case | Area before → after | Area reduction | Required period before → after (ps) | Evidence |
|---|---|---:|---|---|
| 3 | 455.392 → 404.320 | 11.21% | 1402.116 → 1356.885 | Simulation + SAT |
| 5 | 153.748 → 152.684 | 0.69% | 627.276 → 627.276 | Simulation + protocol |
| 6 | 237.272 → 217.322 | 8.41% | 481.921 → 469.647 | Simulation + protocol |
| 7 | 2430.708 → 2063.362 | 15.11% | 934.392 → 809.879 | Simulation + protocol + alternate widths |

Four of eight demo designs now have a recorded improvement under the local checks. This combines offline search and archived live outputs. There was no fresh eight-design live run. Sequential verification is finite. These measurements establish neither signoff timing nor an external score.

Run python -m pytest -q --tb=short --junitxml=runs/v024-review/regression.xml. All 103 tests passed in 128.34 seconds. See runs/v024-review/replays/summary.json and LLM4RTL-v0.2.4-results.zip in the same review directory.

## EXP-0024 — v0.2.3 · 2026-12-20 · In-loop setup control

Modified tree based on 75bdec4, demo f6380d5, original Nangate45 typical, OpenSTA 2.0.17 and EXP-0023 constraints. The same two previously generated case6 outputs were supplied as offline responses, with real simulation, Yosys mapping and final revalidation. First supply the 217.322 µm² result from v022-repeat-2 and then the 210.938 µm² result from v021-pilot-on. The latter improves estimated delay but worsens setup relative to the 481.921 ps original. Trial summaries are in runs/v023-gate/comparison.json.

| Gate | First candidate | Second candidate | Final area µm² | Required period ps |
|---|---|---|---:|---:|
| Off | IMPROVED | IMPROVED | 210.938 | 482.080 from EXP-0023 |
| On | IMPROVED | STA_RISK (+0.159 ps) | 217.322 | 469.647 |

The enabled run rechecked c001 after remapping. Area decreased by 8.408% and the required period by 12.274 ps. A strict no-increase policy rejected even the small positive delta. This comparison tests the decision logic on known candidates. There were no new model calls. Setup values are ideal-clock, pre-layout estimates and exclude hold and reset recovery. The default 10 ns period is illustrative.

Run python -m pytest -q --tb=short --junitxml=runs/v023-review/regression.xml. All 96 tests passed in 119.95 seconds, including tool failure, drift, constraints unmet, configuration and arithmetic edge tests. The failure-path tests inject timing observations and exercise actual verification and mapping. The paired control above ran actual OpenSTA.

## EXP-0025 — v0.2.3 · 2026-12-20 · Live budget comparison

Run both commands from the repository root with PYTHONPATH=src and the configured model credential. All v0.2.3 live runs used strategy planning, 4096 output tokens per request, no retries, at most three calls per case including repairs, 64,000 hard tokens, seed 7, final seed 1000010 and the same setup checks as EXP-0024.

    sta=~/.local/share/llm4rtl/opensta-local/usr/bin/sta
    python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 --sta "$sta" --case case1 --case case5 --case case8 --out runs/v023-fixed
    python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 --sta "$sta" --case case1 --case case5 --case case8 --adaptive-budget --out runs/v023-adaptive

| Case | Soft target | Fixed calls | Adaptive calls | Fixed tokens | Adaptive tokens | Adaptive stop |
|---|---:|---:|---:|---:|---:|---|
| 1 | 4,096 | 3 | 2 | 7,576 | 4,080 | ADAPTIVE_TOKEN_LIMIT |
| 5 | 4,512 | 3 | 2 | 5,820 | 3,789 | ADAPTIVE_TOKEN_LIMIT |
| 8 | 7,776 | 3 | 3 | 8,522 | 8,218 | CALL_LIMIT |
| Total | | 9 | 7 | 21,918 | 16,087 | |

The two groups used matching inputs, versions, baseline measurements and settings apart from the adaptive switch and output locations. Ledgers reconcile with reported token totals. The observed difference was 5,831 tokens (26.60%). Response lengths differed even at equal call counts. This single fixed-first trial cannot isolate the effect of early stopping or estimate long-run savings. All six final outputs were revalidated originals. The case5 success in earlier trials did not recur.

The first fixed-budget case8 response reduced area from 439.964 to 432.782 µm², kept depth 13 and matched the 736.30 ps NLDM estimate. Required period increased from 687.844 to 904.922 ps. The gate rejected it and provided the +217.078 ps regression to the next generation. The adaptive target is a forecast-based stopping rule, so actual usage can exceed it.

## EXP-0026 — v0.2.3 · 2026-12-20 · Arithmetic follow-up

    python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 --sta "$sta" --case case3 --case case4 --out runs/v023-arithmetic

The additional live runs used 6 requests and 16,013 tokens. Across EXP-0025 and EXP-0026 the eight live runs on five distinct inputs consumed 22 requests and 54,018 tokens. None yielded a newly accepted design. Case8 is counted only in EXP-0025. See runs/v023-review/live.json for per-case results.

- Case3 used 5,130 tokens. The first sign expression and its repair mismatched. A second, SAT-proven candidate decreased area from 455.392 to 404.320 µm² but increased depth from 33 to 35 and NLDM delay from 1872.22 to 2101.25 ps.
- Case4 used 10,883 tokens. The repaired strict-borrow attempt incorrectly used bit 8 of a 9-bit difference as borrow. Positive differences of 256 or more can have bit 8 set. The split plan passed verification but reproduced the original mapping.
- An independent case4 rewrite used a 10-bit difference for the 9-bit trial and 8-bit divisor, with borrow in bit 9 and a nonzero test on bits 8 through 0. The 2,000 sampled comparisons and SAT proof passed. Area rose from 806.778 to 831.782 µm², depth from 82 to 91, and estimated delay from 4618.21 to 5944.66 ps.

Offline variants were supplied through the mock response adapter with the same EDA gates. Their labels are experiment identifiers, independent of the planner metadata. Under runs/v023-review, probe.py and refine.py evaluated 34 sign/magnitude rewrites, one corrected strict divider and 26 iterative divider rewrites. None passed all acceptance gates. A case8 sign-storage variant improved area to 439.166 µm² but had +0.001 ps setup delta at the displayed precision. Such tiny differences should not be interpreted as physically significant.

An initial split-zero probe used an invalid mixed wire declaration and failed to compile all 16 variants. These are recorded separately under split/fixed_sub. With the declaration corrected, zero_split.py tested 16 variants under split_fixed/fixed_sub. Each passed SAT at the configured width. The lsb_18 variant used 404.054 µm² and depth 28, but its estimated delay was 1882.15 ps, 9.93 ps above the original bound. None advanced to OpenSTA. Overall, 77 successfully evaluated offline variants plus 16 compile failures yielded no additional eligible result.

The local results archive contains the revalidated case6 RTL from EXP-0024. It reproduces an earlier output and does not constitute a new live win. Offline labels identify source variants in the experiment logs. No external score is inferred.

## EXP-0021 — v0.2.2 · 2026-12-20 · Repeatability before planner changes

Local tree based on 75bdec4, demo f6380d5. Repeat the enabled arm of EXP-0019 on case5, case6 and case7 with the same v0.2.1 code, inputs, mapping, simulation seeds and DeepSeek Flash settings. Two additional batches ran concurrently. Use the command from EXP-0019 with --case case5 --case case6 --case case7 and --out runs/v022-repeat-2 or runs/v022-repeat-3. The repeat batches used 18 requests and 48,269 tokens. Trial 1 comes from EXP-0019 and is excluded from that total.

| Case | Baseline µm² | Trial 1 | Trial 2 | Trial 3 | Smaller final area | Area reduction range |
|---|---:|---:|---:|---:|---:|---:|
| 5 | 153.748 | 152.684 | 152.684 | 153.748 | 2/3 | 0–0.692% |
| 6 | 237.272 | 210.938 | 217.322 | 210.938 | 3/3 | 8.408–11.099% |
| 7 | 2430.708 | 2063.362 | 2066.288 | 2066.288 | 3/3 | 14.992–15.113% |

All six repeat outputs passed the final sampled and protocol checks. The third accumulator run retained the input. Later LIFO attempts included a mismatch and an unknown output after one repair each. Neither displaced a validated candidate. These trials revisit known designs with fixed stimuli. They measure response variability without a repeated control or a held-out benchmark.

## EXP-0022 — v0.2.2 · 2026-12-20 · Arithmetic strategies and budget replay

Local modified planner, same model, tools, seed, stimulus and fixed three-call cap as EXP-0019. Run the live-multi command with --case case3 --case case4 --case case8 --out runs/v022-arithmetic. This batch used 7 calls and 16,633 tokens. Total new live consumption across EXP-0021 and EXP-0022 was 25 calls and 64,902 tokens. No API calls were needed for proof replay, token replay or setup checks.

| Case | Calls | Tokens | Observation | Selected |
|---|---:|---:|---|---|
| 3 | 3 | 5,139 | Sign/magnitude passed but grew from 455.392 to 474.012 µm². Estimated delay decreased from 1872.22 to 1835.08 ps. The next plan failed formal verification after repair. | Original |
| 4 | 1 | 3,442 | Strict subtraction passed 2,000 samples. The live SAT step exceeded 30 seconds and the batch reported a validated fallback with a nonzero exit. | Original |
| 8 | 3 | 8,052 | Iteration control reduced depth 13 → 12 and estimated delay 736.30 → 682.42 ps, but grew from 439.964 to 451.668 µm². Conditional negation tied baseline metrics. Shared arithmetic also grew. | Original |

An independent 180-second rerun of the unchanged case4 equiv.ys proved equivalence in about 56 CPU seconds. After separating SAT time from other tool limits, the same candidate went through a one-candidate mock replay with real EDA and formal_timeout=120. SAT proved equivalence, then the mapped signature matched the original at 806.778 µm², depth 82 and 4618.21 ps. Its status was NETLIST_DUPLICATE. The original live error remains under runs/v022-arithmetic. The independent proof and replay are under runs/v022-review/case4. The second arithmetic strategy for this design has no live evidence in this batch.

Replay only retry-free requests with complete usage. The following commands assume the repository root and PYTHONPATH=src. Use the same five batch directories for EXP-0023.

    batches="runs/v021-pilot-on runs/v021-batch-on runs/v022-repeat-2 runs/v022-repeat-3 runs/v022-arithmetic"
    python scripts/replay_budget.py --out runs/v022-review/budget.json $batches

The 17 records include the earlier enabled arm. The forecast would skip four of 49 calls, totaling 10,214 of 127,485 tokens (8.01%). The omitted calls were the third call of the original barrel and iterative divider, the third accumulator trial and the new iterative divider trial. None of those calls improved the incumbent. This is an in-sample counterfactual and does not establish live savings. The flag --adaptive-budget remains opt-in.

## EXP-0023 — v0.2.2 · 2026-12-20 · Independent setup audit

OpenSTA 2.0.17, Debian amd64 package opensta_0~20191111gitc018cb2+dfsg-1, locally measured package SHA-256 a7e48ea4fb0c3d96c3cf9f65514f6d5e557ebbd6f4a4b9017c6b511b117c7dbc. Yosys exported the archived mapped JSON to Verilog and checked the re-imported connectivity signature. The library digest matched the run manifest. Use the same batches variable as above and a fresh selection directory.

    python scripts/audit_sta.py --sta ~/.local/share/llm4rtl/opensta-local/usr/bin/sta --out runs/v022-review/sta $batches
    python scripts/select_audited.py --audit runs/v022-review/sta/summary.json --out runs/v022-review/selected $batches

Controlled comparison with a 10 ns ideal or virtual clock, 20 ps input transitions, 2 fF output load, zero I/O delays and reset inputs excluded. All 34 checks reported setup slack. All met this illustrative period. Fifteen of 17 pairs had no increase in required period. Two LIFO runs with the same smallest area increased it by 0.159 ps, despite improved NLDM estimates. At this scale the sign is sensitive to modeling assumptions. A strict no-increase rule excludes both. Unchanged outputs on cases 1–4 and 8 retained baseline timing. The table uses period minus worst setup slack in ps.

| Case | Baseline | Trial 1 | Trial 2 | Trial 3 | Exported trial | Exported area gain |
|---|---:|---:|---:|---:|---:|---:|
| 5 | 627.276 | 627.276 | 627.276 | 627.276 | 1 | 0.692% |
| 6 | 481.921 | 482.080 | 469.647 | 482.080 | 2 | 8.408% |
| 7 | 934.392 | 809.879 | 793.757 | 793.757 | 1 | 15.113% |

Selection minimizes area among eligible final outputs, with earlier input order breaking exact ties. Selected case5, case6 and case7 passed 800+24, 320+150 and 200+24 sampled and protocol checks respectively. The adder also passed both alternate parameter checks. This is a best-of-three selection. Sequential equivalence, physical signoff and an external score remain unestablished.

Regression with python -m pytest -q --tb=short --junitxml=runs/v022-review/regression.xml passed all 84 tests in 193.92 seconds. An initial test incorrectly expected a third attempt on a two-candidate fixture. Raising that test fixture limit to three isolated the adaptive decision. Both combinational and sequential end-to-end tests also confirm that early stopping preserves final verification.

## EXP-0018 — v0.2.1 · 2026-12-20 · Structural deduplication

Run python -m pytest -q --tb=short --junitxml=runs/v021-regression.xml. All 70 tests passed with zero skips or failures. The five dedicated tests in tests/test_netlist.py include register feedback with renamed instances, changed connectivity and constants, strategy selection, and live EDA on two offline fixtures. The two fixtures stopped after two previously seen mappings. The first two calls still required synthesis.

## EXP-0019 — v0.2.1 · 2026-12-20 · Paired live comparison

One paired run per design on local changes based on 75bdec4. Upstream f6380d5, mapped_area_depth_v2_nldm_register_cut, Nangate45 typical, seed 7 and final seed 1000010. Same model, toolchain, stimulus, parameter checks and per-design budget. DeepSeek Flash, thinking disabled, maximum 4096 output tokens per request, three calls per design including repairs, no transport retries. Planning and structured delta feedback were enabled together. Both arms retained the same repair diagnostics and duplicate handling.

Use python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 with --case case6 --case case7 for the pilot and --case case1 --case case2 --case case3 --case case4 --case case5 --case case8 for the remaining designs. Each subset ran once with and once without --no-strategy. Output directories were runs/v021-{pilot,batch}-{on,off}. The two arms ran concurrently, so summed per-case elapsed times include contention. Compare completed runs with the following command.

    python scripts/compare_demo.py --on runs/v021-pilot-on runs/v021-batch-on --off runs/v021-pilot-off runs/v021-batch-off --out runs/v021-review/comparison.json

The comparison checked the archived inputs, configurations, baseline metrics, final validation status and request ledgers. The table shows the selected output after fallback. Positive percentages indicate reductions.

| Case | Area off → on (µm²) | Area gain | Delay off → on (ps) | Delay gain | Depth off → on | Tokens off / on |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 39.368 → 39.368 | 0% | 237.54 → 237.54 | 0% | 4 → 4 | 6105 / 7474 |
| 2 | 90.174 → 90.174 | 0% | 943.51 → 943.51 | 0% | 12 → 12 | 5406 / 6292 |
| 3 | 455.392 → 455.392 | 0% | 1872.22 → 1872.22 | 0% | 33 → 33 | 4758 / 5267 |
| 4 | 806.778 → 806.778 | 0% | 4618.21 → 4618.21 | 0% | 82 → 82 | 9140 / 11374 |
| 5 | 153.748 → 152.684 | 0.69% | 616.45 → 616.45 | 0% | 11 → 11 | 5163 / 5507 |
| 6 | 237.272 → 210.938 | 11.10% | 379.29 → 356.63 | 5.97% | 5 → 4 | 5710 / 5619 |
| 7 | 2430.708 → 2063.362 | 15.11% | 1059.57 → 964.11 | 9.01% | 18 → 17 | 8547 / 13041 |
| 8 | 439.964 → 439.964 | 0% | 736.30 → 736.30 | 0% | 13 → 13 | 7428 / 8009 |

| Group | Adopted | Equal-weight mean area gain | Calls | Tokens | Elapsed sum (s) | Mapped duplicates | Repairs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Off | 0/8 | 0% | 23 | 52257 | 144.979 | 8 | 4 |
| On | 3/8 | 3.36% | 24 | 62583 | 158.457 | 5 | 3 |

Case5 is a marginal mapped gain with unchanged register count. In case6 the first failed EMPTY observation was repaired, then c002 further reduced area. The selected RTL retained a binary pointer and removed unreachable storage clears. It did not implement the suggested one-hot scheme. Case7 precomputed local sums, kept literal slice bounds, and reduced sequential cells from 360 to 270. All three selected outputs passed the second verification and remap. The control adder repeated the baseline mapping twice and stopped one call early. The switch increased tokens by 19.76% across the eight cases. One observation per case cannot establish reproducibility or transfer to unseen designs.

## EXP-0020 — v0.2.1 · 2026-12-20 · Separate repair and independent checks

Run python scripts/replay_repair.py --config runs/v021-pilot-on/adder64/config.json --failed runs/v020-live/adder64/runs/20261219T163635Z-42cf026c/final/optimized.v --out runs/v021-repair. The original generated adder from EXP-0016 failed at the 60/15 override, sample 4. Only the repair went to the endpoint. The manually corrected file from EXP-0017 was excluded. One request (6456 tokens) yielded 2066.288 µm², 964.11 ps, depth 17 and 270 registers. Area and estimated delay fell by 14.99% and 9.01%. Independent final validation passed the original 200 samples, 24 protocol samples and 64 additional samples at each alternate width.

Additional checks in runs/v021-review/check.py and held-out.json used a new 4096-cycle random stack trace with enable, reset and valid-data masking, 4096 automatic accumulator samples, and 4096 samples each for the fresh and repaired adders. Each adder was checked at stage widths 14, 15, 16, 17 and 20 with corresponding data widths of four times the stage width. All 16,384 sampled comparisons matched. These tests are finite and NLDM delays are pre-layout estimates.

EXP-0019 used 47 requests and 114840 tokens. Including the independent repair gives 48 requests and 121296 tokens. No pricing schedule was configured and no official score is inferred.

## EXP-0015 — v0.2.0 · Offline strategy controls · 2026-12-20

The working tree was based on 75bdec4 with local changes. The upstream revision was f6380d5 and the evaluator was mapped_area_depth_v2_nldm_register_cut. Run python -m pytest -q --tb=short --junitxml=runs/v020-release.xml. All 65 tests passed with zero skips. Run python scripts/benchmark_demo.py mock --case case6 --case case7 --out runs/v020-release-mock and repeat with --no-strategy --out runs/v020-release-control. Both conditions detected the injected error, repaired, revalidated and rejected duplicate source. Fixtures return predetermined RTL, so matching results test the workflow only.

## EXP-0016 — v0.2.0 · Live pilot · 2026-12-20

Run python scripts/benchmark_demo.py live-multi --model deepseek-flash --thinking disabled --max-output-tokens 4096 --max-retries 0 --case case6 --case case7 --out runs/v020-live. Three calls per design including repairs. Seed 7 and final seed 1000010. At the time of generation the stack protocol used 144 samples and the adder was checked at the default width. The release adds checks described in EXP-0017.

| Case / candidate | Requested strategy | Area µm² | Delay ps | Depth | Registers | Initial decision |
|---|---|---:|---:|---:|---:|---|
| 6 reference | — | 237.272 | 379.29 | 5 | 24 | Retained |
| 6 c001 | storage_writes | 239.932 | 399.04 | 5 | 24 | Timing risk |
| 6 c002 after repair | parallel_terms | 229.026 | 473.22 | 5 | 25 | Timing risk |
| 7 reference | — | 2430.708 | 1059.57 | 18 | 360 | Baseline |
| 7 c001 | compact_pipeline | 2066.288 | 964.11 | 17 | 270 | Selected at default width |
| 7 c002 | shared_arithmetic | 2066.288 | 964.24 | 17 | 270 | Equal area |
| 7 c003 | register_enable | 2066.288 | 964.11 | 17 | 270 | Equal area |

Case6 c002 initially failed EMPTY on sample 0. One repair passed the original observations. Area fell 3.48% and estimated delay rose 24.76%, so the search retained the reference. Case7 moved partial sums ahead of the operand delay chains, saving 90 registers. Sequential area decreased 478.800 µm² and combinational area increased 114.380 µm². Net area fell 14.99% and delay fell 9.01% at 64/16. The subsequent parameter audit limits this claim.

Measured usage was 5,670 tokens and 16.37 s for case6, 12,578 tokens and 24.93 s for case7. Total 18,248 tokens across six calls. No price schedule was configured. Wall times include local tools. There was no simultaneous live control or repeated trial. The results do not establish a causal advantage over the old prompt or an external score.

## EXP-0017 — v0.2.0 · Offline follow-up · 2026-12-20

The selected live adder passed 4,096 extra default-width samples at seeds 12011 and 94151. The reference uses literal lower slice bounds 16, 32 and 48. Replacing them with stage-width expressions changed behavior at DATA_WIDTH/STG_WIDTH of 60/15 and 80/20. With seed 1337 these differed at zero-based samples 4 and 6.

A separate manually corrected version restored the six original slice bounds. It passed both 2,048-sample default runs, 256 samples at each alternate width and the original 200 plus 24 protocol observations with both seeds. Default mapped metrics remained 2066.288 µm², 964.11 ps, depth 17 and 270 sequential cells. A guarded offline workflow rejected the raw candidate and accepted the supplied correction after independent revalidation including 64 samples per alternate width. The correction was supplied offline and is excluded from model-only gains.

The longer stack test drives four pushes, enabled reset and a subsequent pop. The reference keeps FULL asserted at reset when already full. The repaired model candidate cleared it. The new test detects this at sample 148. The selected stack fallback was unchanged.

Replay of all five measured live candidates with the strengthened validation caught all three adder variants at 60/15 and the repaired stack candidate on reset. Only the first stack candidate passed functional replay, and its original timing measurement exceeded the limit. Thus neither design had an eligible unassisted model improvement under the expanded checks. The offline correction remains a separate result.

Evidence under runs/v020-check includes check.py, checks.json, replay.py, replay.json, guarded.py, guarded.json and case7_preserve_slices.v. These local artifacts depend on the saved live outputs and the local configuration snapshots. The API was not called after enabling the new checks. All timing figures are NLDM estimates. Sequential evidence is finite.

## EXP-0012 — v0.1.1 2026-12-20 · Demo metric parsing

Pinned f6380d5. Run python -m pytest tests/test_quality.py -q and python scripts/evaluate_quality.py --out runs/v011-audit --candidate case6=tests/fixtures/lifo_pointer_repair.v. Four tests passed (runs/v011-quality.xml). Eight baselines and one handwritten candidate synthesized. The demo log and JSON agreed for each top.

| Case | Demo top area (µm²) | Demo LTP | Area status |
|---|---:|---:|---|
| 1 | 44.688 | 3 | OK |
| 2 | 88.578 | 12 | OK |
| 3 | 458.318 | 33 | OK |
| 4 | 796.670 | 75 | OK |
| 5 | — | 60 | INCOMPLETE_AREA |
| 6 | — | 15 | INCOMPLETE_AREA |
| 7 | — | 65 | INCOMPLETE_AREA |
| 8 | — | 78 | INCOMPLETE_AREA |

Case1 previously used the child values 1.862 and 1. Cases 5–8 have unmapped register types. The old case6 demo gain is invalid. No score is inferred from this parsing test. Artifact runs/v011-audit/quality_audit.json.

## EXP-0013 — v0.1.2 2026-12-20 · Timing-aware selection

Run python -m pytest tests/test_evaluation.py tests/test_quality.py tests/test_pipeline.py -q (24 passed) and python -m pytest tests/test_lifo_protocol.py -q (2 passed). Evidence in runs/v012-timing.xml and runs/v012-lifo.xml. Repeated EXP-0012 with --out runs/v012-audit and the same fixture. All eight baseline estimates were available. The mapped_area_depth_v2_nldm_register_cut evaluator uses nominal slew, pin loads and register cuts. These are pre-layout estimates only.

Case6 passed simulation and decreased area from 237.272 to 235.676 µm² with depth 5 unchanged. Delay increased from 379.29 to 436.98 ps (+15.21%). The audit and the full mock workflow both rejected the handwritten candidate. The graph retained the original. Demo agreement is unknown due to partial area. No LLM gain or external score is claimed.

## EXP-0014 — v0.1.3 2026-12-20 · Candidate proof and protocol gates

The pinned f6380d5 baseline suite compared equivalent wrappers and directed mutants with the same reference RTL. Each mutant failed ordinary simulation and was independently checked by SAT or protocol simulation. All eight baseline workflows completed.

| Design | Positive control | Negative control | Archived model candidate | Area gain | NLDM delay gain |
|---|---|---|---|---:|---:|
| case1 | SAT, all inputs | SAT witness | FORMAL_PASS | 0% | 0% |
| case2 | SAT, 5/5 modes | SAT witness in mode 0 | FORMAL_PASS | -0.295% | -6.990% |
| case3 | SAT, all inputs | SAT witness | FORMAL_PASS | 0% | 0% |
| case4 | SAT, all inputs | SAT witness | FORMAL_PASS | 0% | 0% |
| case5 | 24 protocol cycles | valid_out, sample 3 | PROTOCOL_PASS | -2.595% | +3.947% |
| case6 | 144 protocol cycles | dataOut, sample 1 | PROTOCOL_PASS | 0% | 0% |
| case7 | 24 protocol cycles | o_en, sample 2 | PROTOCOL_PASS | 0% | 0% |
| case8 | 87 protocol cycles | res_valid, sample 9 | PROTOCOL_PASS | 0% | 0% |

Protocol coverage includes gaps, count boundaries and resets, a 16-cycle LIFO sequence followed by 128 seeded cycles, pipeline carry boundaries and bubbles, division with sign combinations, zero divisor, stalled ready and reset in flight. Indices are zero-based. Sequential checks are finite. Positive percentages mean reductions.

Offline audit of eight saved model candidates across different runs, including repairs for cases 3, 4 and 6. No API requests. Source paths and measurements are in runs/v013-replay/quality_audit.json. Rerun scripts/evaluate_quality.py with --candidate caseN=path for each saved candidate. Six unchanged areas, two regressions and no accepted improvement. No external score is inferred.

Run python scripts/benchmark_demo.py baseline --out runs/v013-baseline and python scripts/benchmark_demo.py mock --out runs/v013-mock. The baseline and replay were captured before the package version bump. The final mock run verified rejection, repair, deduplication and selection for 8/8 cases. Equivalent wrapper fixtures were selected in case6 (237.272 to 225.302 µm², 379.29 to 355.93 ps) and case7 (2430.708 to 2428.314 µm², 1059.57 to 1013.51 ps). The case6 wrapper differs from the handwritten pointer fixture in EXP-0013. These changes reflect mapping sensitivity and are excluded from model gains.

Final command python -m pytest -q --tb=short --junitxml=runs/v013-release.xml. All 57 tests passed with zero skips. Coverage includes an error at a=77, b=83 missed by eight sampled vectors and detected with SAT. Other checks cover incomplete proofs, timeouts and both CLI entry points after an import formatting error was fixed.

## EXP-0003 — Eight benchmark baselines

The first run with unmodified v0.1 automatic stimulus synthesized all eight designs and completed self-comparison on six. Floating-point rounding and LIFO hit unknown-value checks. The adapted suite restricts rounding to defined modes and checks LIFO data only on scheduled pops; LIFO flags remain strict. Upstream RTL files are unchanged.

| Design | Area (µm²) | Logic depth | Samples | Directed mutant detected at |
|---|---:|---:|---:|---|
| barrel_shifter | 39.368 | 4 | 2048 | out, sample 1 |
| verified_accu | 153.748 | 11 | 800 | valid_out, sample 5 |
| fp_rounding | 90.174 | 12 | 2000 | abs_rounded_o, sample 8 |
| fixed_point_subtractor | 455.392 | 33 | 2000 | c, sample 0 |
| div_16bit | 806.778 | 82 | 2000 | result, sample 0 |
| LIFObuffer | 237.272 | 5 | 320 | dataOut, sample 4 |
| verified_adder_64bit | 2430.708 | 18 | 200 | o_en, sample 2 |
| verified_radix2_div | 439.964 | 13 | 600 | res_valid while waiting, sample 9 |

Sample indices are zero-based. Each original also passed the workflow's output-inversion self-check and final simulation and resynthesis. This measures preservation of the reference RTL under finite tests and does not establish mathematical correctness, formal equivalence, or timing closure.

Reproduce from the project root on Linux/WSL with the installed dependencies and standard cell library:

```sh
git clone --no-checkout https://github.com/alex00153/opti_demo.git third_party/opti_demo
git -C third_party/opti_demo checkout --detach 54e669c5331a593c8c903cc47411b367291c0f32
python scripts/benchmark_demo.py strict --out runs/demo8-initial
python scripts/benchmark_demo.py baseline --out runs/demo8-baseline
python scripts/benchmark_demo.py mock --out runs/demo8-mock-verified
```

The strict command is expected to exit nonzero on the two known cases. Each run writes a per-case configuration and a summary JSON; diagnostic folders contain logs and first mismatches.

## EXP-0004 — Mock workflow on all eight designs

All eight runs rejected the directed mutant, accepted a non-inverting wrapper as a repair, rejected the repeated wrapper as a duplicate, and passed final revalidation. There were 24 fixture responses and no live API calls. Six results kept the original. For two designs, synthesis mapped the wrapper to different cell combinations: LIFObuffer changed from 237.272 to 225.302 µm² at depth 5, and verified_adder_64bit changed from 2430.708 to 2428.314 µm² at depth 18. These are fixed-fixture effects, not model-generated improvements.

The project regression passed 33 tests with zero skips. It includes a forced final mapping failure to verify fallback, a failed case followed by a successful case in the same batch, and a check that output masking still rejects an unknown value in a valid sample. See `runs/demo8-regression.xml`.

## EXP-0005 — Live single-request barrel shifter pilot

On 2026-11-19, `live-single --model deepseek-flash --case barrel` made one real request. Provider usage: 1,399 input tokens and 4,096 completion tokens, all of the latter counted as reasoning, for 5,495 total tokens. The workflow reported `MODEL_OUTPUT_ERROR` before candidate simulation or synthesis. The original passed final revalidation and was retained at 39.368 µm² and logic depth 4. Run time was 45.96 s. Summary: `runs/demo8-live-pilot-barrel/summary.json`.

## EXP-0006 — Live barrel shifter pilot with thinking disabled

The same barrel shifter benchmark made one `deepseek-flash` request with `--thinking disabled`. The candidate passed the exhaustive 2,048-vector simulation and mapped to 39.368 µm² and logic depth 4, matching the original, which was retained and revalidated. Measured usage was 1,373 input and 993 output tokens (2,366 total); API time was 3.74 s and run time 12.56 s. Summary: `runs/demo8-live-pilot-barrel-no-thinking/summary.json`.

Live runs require an explicit model ID and an exported local `LLM4RTL_API_KEY`. The benchmark runner defaults to thinking disabled. The `live-single` and `live-multi` modes cap requests at one and three per case, respectively. The pilot establishes live workflow operation on one combinational design; no single versus multi comparison was run.

## EXP-0007 — Numbered benchmark layout

The [upstream change](https://github.com/alex00153/opti_demo/compare/54e669c...f6380d5) renamed the retained RTL files to `case/caseN/rtl.v` and their stimulus files to `case/tb/caseN_tb.v`. Git blob comparison found all eight stimuli byte identical. Four RTL files (case1, case3, case5, case7) differ only by the final newline; the other four are byte identical. The Demo menu now defaults to case1 and removed the older examples.

The adapted runner reproduced all eight baseline areas, logic depths and sample counts from EXP-0003. All eight equivalent controls passed, all eight directed mutants were rejected, and all eight final baselines passed revalidation. All eight Mock runs passed. Six kept the reference; the same two Mock fixtures (case6 and case7) retained their previously measured improvements.

The live experiment ran one `deepseek-flash` attempt per case with thinking disabled, followed by a separate repeat for cases whose first attempt failed at transport. No live candidate improved the selection metric.

| Case | Final observation after the separate transport repeat, if any |
|---|---|
| case1 | Candidate passed simulation and mapping; 39.368 µm² and depth 4 matched baseline |
| case2 | Candidate passed simulation and mapping; area rose from 90.174 to 90.440 µm²; depth 12 |
| case3 | Model returned multiple code blocks including two alternative tops; strict extraction rejected it |
| case4–case6 | Both attempts had transport errors; no candidate received |
| case7 | Repeat produced a simulated and mapped candidate; 2430.708 µm² and depth 18 matched baseline |
| case8 | Repeat received a response that did not finish normally; no candidate evaluated |

Five provider responses reported a combined 17,644 tokens; eight transport-failed attempts had no usage report, so total usage across all attempts is unknown. All eight references passed final revalidation on the primary batch. Local summary folders: `runs/demo8-f6380d5-baseline`, `runs/demo8-f6380d5-mock`, `runs/demo8-f6380d5-live-single`, and `runs/demo8-f6380d5-live-transport-retry`.

For the new layout, check out upstream revision `f6380d5996c515b34ae791de821a6c04987f6cec` in `third_party/opti_demo` and use the same commands as EXP-0003 and EXP-0004 with new output directories. Use `--case caseN` or the semantic alias to select a subset.

## EXP-0008 — Live output format retest

The prompt asks for one complete RTL source without explanations or alternatives. The usage log records the provider's finish reason. Both cases used DeepSeek Flash with thinking disabled and the existing 4,096-token output cap.

- case3 (`--repair-once`): both replies finished with `stop` and parsed as single RTL sources. Both differed from the reference for `a=0xffffffff, b=0x7fffffff` (reference `c=0x7ffffffe`; candidate `c=0x80000000`). No candidate was synthesized. Total measured usage: 1,759 tokens. Summary: `runs/demo8-output-fix-case3/summary.json`.
- case8: the reply finished with `stop` and used 750 output tokens. The candidate passed 600 simulation samples and mapped to 439.964 µm² and depth 13, the same as the reference. Total measured usage: 2,147 tokens. Summary: `runs/demo8-output-fix-case8/summary.json`.

Both runs retained their reference RTL after final revalidation. The case8 output cap did not need an increase on this run.

## EXP-0009 — Transport recheck for case4–case6

On 2026-11-22, one DeepSeek Flash request per case completed normally with finish reason `stop`, for 5,661 reported tokens total. The previous connection failure did not recur in these three requests.

- case4: simulation rejected the candidate at `A=256, B=1`, where the reference result was 255 and the candidate result was 256.
- case5: simulation passed, but area rose from 153.748 to 157.738 µm² while depth remained 11.
- case6: the candidate uses a rising clock edge. The interface checker compared the polarity of a Yosys asynchronous memory-read cell even though its clock was disabled (`CLK_ENABLE=0`). The candidate did not reach simulation; its behavior is unconfirmed.

All three originals passed final revalidation and were retained. Summary: `runs/demo8-transport-recheck-20261122/summary.json`.

After the checker fix, the saved case6 candidate passed interface analysis and reached simulation without another API call. The waveform shows that it missed the first push, then marked the stack empty one pop too early. At sample index 7 (96 ps), the reference produced `dataOut=0100`, while the candidate produced `xxxx` during a required read. The strict validator returned `INCONCLUSIVE`; the candidate was not synthesized. Offline result: `runs/demo8-case6-clock-recheck/summary.json`.

## EXP-0010 — Offline case6 pointer repair

The handwritten fixture decides whether to push or pop from the current stack pointer instead of the previous output flags. The 16-sample directed protocol checks the first transaction after reset, full/empty behavior, four-value LIFO order, and disabled writes, reads, and reset. The reference and handwritten repair passed. The saved model candidate was rejected on the first pop (sample index 1, 36 ps) with unknown data, and the inverted-pop negative control mismatched at the same sample.

The handwritten repair also passed the existing 320-sample simulation with both the original and independent revalidation seeds. Mapping changed from 237.272 to 235.676 µm² (0.67% lower); logic depth stayed at 5. The upstream reference was kept unchanged. No model requests were made. Summary: `runs/demo8-case6-pointer-repair/summary.json`.

## EXP-0011 — Replay and repair historical failures

On 2026-11-27, the saved failing candidates were replayed through validation, followed by a single repair per design. In the offline control, all three repaired candidates passed; the case3 and case4 controls use the original logic, and case6 uses the existing handwritten fixture. In the live arm, only the repair step was sent to DeepSeek Flash (three calls; 7,362 measured tokens).

| Case | First failure from the saved candidate | Live repair | Mapped area / depth |
|---|---|---|---|
| case3 | Boundary vector produced a different sign/magnitude result | Simulation passed with both seeds (2,000 samples each) | 455.392 µm² / 33, unchanged |
| case4 | A=256, B=1 returned 256 instead of 255 | Simulation passed with both seeds (2,000 each) | 806.778 µm² / 82, unchanged |
| case6 | EMPTY remained asserted on first push (sample index 0), before the later X | Simulation passed with both seeds (320 each) and the 16-sample directed protocol | 237.272 µm² / 5, unchanged |

All live runs retained the original because none improved the mapping. The separate regression forces candidate-only X/Z and exercises the repair route; case6 in this replay reached repair through its earlier binary mismatch. All 38 regression tests passed. Replay script, input provenance, prompts and summaries: `runs/demo8-repair-feedback/`.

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

The next generalization experiment needs held-out RTL and a fixed evaluation contract. Report model-only, structural-only and combined results separately.
