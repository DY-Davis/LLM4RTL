import json
import re
from dataclasses import asdict
from .models import PipelineError

SYSTEM = """Optimize the editable Verilog source below. Return only the final complete Verilog
source file, either as plain text or in one Verilog code fence. Do not include prose,
pseudocode, alternative designs, or additional code blocks. Use a concise implementation
and include every required module through its endmodule. Preserve the module interfaces, parameter
semantics, reset behavior, cycle latency and legal-input behavior. No added pipeline,
test-only constructs, synthesis/simulation conditionals or assumptions. Only edit this
source; dependencies and evaluation are fixed. Aim for smaller mapped area with no
increase in logic depth. Yosys opt and ABC already remove dead code and simple Boolean
redundancies, so avoid cosmetic rewrites; prioritize genuine structural improvements
(sharing adders/subtractors/comparators, pruning unused state/register bits, flattening
redundant mux/control trees, and reusing common subexpressions). Do not repeat a strategy
that already failed or produced no gain in ATTEMPT HISTORY. Functional evidence is finite
simulation, so do not exploit test limitations.
"""


def _format_binary_hex(value):
    if value is None or set(value) - {"0", "1"}:
        return value
    digits = (len(value) + 3) // 4
    return f"{value} (0x{int(value, 2):0{digits}x})"


def _annotate_counterexample(counterexample):
    annotated_trace = []
    for step in counterexample.get("trace", []):
        annotated_trace.append({
            "sample": step["sample"],
            "time_fs": step["time_fs"],
            "inputs": {k: _format_binary_hex(v) for k, v in step["inputs"].items()},
            "reference": _format_binary_hex(step["reference"]),
            "candidate": _format_binary_hex(step["candidate"]),
        })
    return {"port": counterexample.get("port"), "trace": annotated_trace}


def strategy_block(strategy):
    if not strategy:
        return ""
    block = "\nSTRATEGY (apply only where semantics permit):\n" + json.dumps(strategy) + "\n"
    if strategy.get("id") == "split_arithmetic":
        block += (
            "If this is the described sign/magnitude operation, implement BOTH halves explicitly. "
            "A mux of two full-width arithmetic expressions does not implement this plan. "
            "Use an elaboration-time guard for small widths and preserve original parameters. "
            "For 1 <= K < W, use this low slice pattern, adapting names to the design:\n"
            "wire [K:0] minus = {1'b0,x[K-1:0]} - {1'b0,y[K-1:0]};\n"
            "wire [K:0] plus = {1'b0,x[K-1:0]} + {1'b0,y[K-1:0]};\n"
            "wire [K:0] lo = same ? minus : plus;\n"
            "wire cin = lo[K] ^ same;\n"
            "Feed cin to the high adder. Use the low borrow for the strict comparison on equal high slices.\n")
    return block


def parameter_contract(cfg):
    if not cfg.parameter_checks:
        return ""
    return ("\nPreserve original parameter behavior, including literal slice bounds and "
            "implicit truncation or extension, even if a generalized expression looks cleaner. "
            "Additional configurations: " + json.dumps(cfg.parameter_checks) + "\n")


def build_prompt(cfg, profile, source, baseline, best, feedback, history=None, strategy=None):
    hist_block = ""
    if history:
        hist_block = "\nATTEMPT HISTORY:\n" + "\n".join(history[-8:])
    baseline = {k: v for k, v in baseline.items() if k != "netlist_id"}
    best = {k: v for k, v in best.items() if k != "netlist_id"}
    return (SYSTEM + "\nTOP: " + cfg.top + "\nPROFILE:\n" + json.dumps(asdict(profile)) +
            "\nESTIMATED DELAY LIMIT (ps): " + str(cfg.max_delay_ps if cfg.max_delay_ps is not None
                                                    else baseline.get("est_delay_ps")) +
            "\nBASELINE:\n" + json.dumps(baseline) + "\nBEST:\n" + json.dumps(best) +
            parameter_contract(cfg) + strategy_block(strategy) + hist_block + "\nRECENT FEEDBACK:\n" + feedback[-2400:] +
            "\nEDITABLE SOURCE:\n" + source)


def build_repair_prompt(cfg, profile, reference, failed_source, validation, feedback, strategy=None):
    diagnosis = ""
    if any(v["status"] != "PASS" for v in validation.get("parameter_results", [])):
        diagnosis = ("\nThe default width passed. Compare every part-select with the original. "
                     "Restore the exact bounds and intermediate wire widths, including fixed lower "
                     "indices. A wider slice is truncated on assignment and a narrower one is "
                     "extended BEFORE arithmetic. Keep the optimized pipeline and change only "
                     "what is needed for all parameterizations.\n")
    elif validation.get("protocol_status") == "MISMATCH":
        diagnosis = ("\nCheck enable and reset priority. A register with no assignment in a "
                     "branch retains its previous value. Preserve that even during reset.\n")
    counterexample = validation.get("counterexample")
    evidence = ""
    if counterexample:
        evidence = "\nCOUNTEREXAMPLE (binary with hex, null means not observed):\n" + json.dumps(
            _annotate_counterexample(counterexample), separators=(",", ":"))
    return (
        "Repair the failed candidate against the original RTL, which is the behavioral reference. "
        "Preserve its bit-level arithmetic, boundary behavior, clock, reset and cycle latency, "
        "even when the original differs from a textbook implementation. Fix the root cause "
        "of the failing observation, not the test vector. Do NOT simply revert to the original "
        "RTL; preserve the structural area/depth optimization intent while fixing the bug. "
        "Return only one complete Verilog file, without explanations, pseudocode, or alternative "
        "blocks. Do not add test-only constructs.\n"
        f"TOP: {cfg.top}\nPROFILE:\n{json.dumps(asdict(profile))}\n"
        f"{parameter_contract(cfg)}{strategy_block(strategy)}"
        f"FAILURE: {validation.get('status', 'MODEL_OUTPUT_ERROR')}: {feedback[-2400:]}"
        f"{diagnosis}{evidence}\nORIGINAL REFERENCE RTL:\n{reference}\nFAILED CANDIDATE RTL:\n"
        f"{failed_source if failed_source is not None else '(No parseable RTL was produced.)'}"
    )


def extract_rtl(text, top):
    fence = chr(96) * 3
    source = text.strip()
    if fence in source:
        block = re.fullmatch(fence + r"(?:verilog|systemverilog|v)?[^\S\n]*\n(.*?)" + fence,
                             source, flags=re.S | re.I)
        if not block or source.count(fence) != 2:
            raise PipelineError("MODEL_OUTPUT_ERROR",
                                "Return only one complete Verilog file; omit prose and alternatives")
        source = block[1]
    if not source or not re.search(r"\bmodule\s+" + re.escape(top) + r"\b", source):
        raise PipelineError("MODEL_OUTPUT_ERROR", "Expected exactly one complete RTL source")
    if re.search(r"\$(?:system|fopen|readmem|finish|stop)|translate_off|" +
                 chr(96) + r"ifdef\s+SYNTHESIS", source, re.I):
        raise PipelineError("MODEL_OUTPUT_ERROR", "Disallowed simulation-only constructs")
    return source.strip() + "\n"
