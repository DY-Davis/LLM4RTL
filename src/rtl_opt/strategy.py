"""Deterministic strategy selection from RTL operators and mapped area."""
from collections import Counter


GUIDANCE = {
    "sign_magnitude": (
        "If equal signs select subtraction and opposite signs select addition, share one "
        "W-bit magnitude adder. Let sub be signs_equal. Compute low = A + (B XOR "
        "{W{sub}}) + sub modulo 2^W, with widths explicit. Keep an unsigned strict "
        "magnitude comparison in parallel. For equal signs forward the original first "
        "sign even on zero or underflow. Emit exactly one shared low expression, not "
        "separate sum and diff wires. For opposite signs select the sign of A when "
        "A>B, otherwise B, then clear it on zero TRUNCATED sum. Follow the actual RTL."),
    "split_arithmetic": (
        "When equal signs mean unsigned X-Y modulo 2^W and opposite signs mean X+Y, "
        "split W-bit magnitudes with K near half width (for W>=5 try K=(W-2)/2). "
        "Compute both K+1-bit zero-extended "
        "low sum and low difference in parallel. Select lo = same ? minus : plus. "
        "The high carry-in is lo[K] XOR same. Compute high bits with one adder, "
        "Xhi + (Yhi XOR replicated same) + carry_in, truncated to W-K bits. "
        "Compare high halves first. On equality strict X>Y uses !minus[K] AND "
        "(|minus[K-1:0]). Preserve first sign for equal signs. Otherwise select "
        "the sign of the larger magnitude, ties to the second, cleared on zero "
        "truncated result. A compact sign formula is (same & sa) | ((sa ^ !gt) "
        "& !same & (|low)). Preserve small widths using a generate guard. W=1 has "
        "low=X^Y and gt=X>Y. For W>1 always use 1<=K<W."),
    "magnitude_sign": (
        "Factor sign logic independently from the arithmetic. If sa==sb outputs "
        "{sa,A-B} and otherwise the sign of the greater magnitude with ties to B, "
        "use sa==sb ? sa : ((sa XOR !(A>B)) AND (|low)). For this rule low is "
        "the W-bit selected add/sub result, not the full-precision sum. Use a "
        "single output magnitude mux. Do not substitute a signed absolute difference."),
    "strict_split": (
        "Split each W+1 bit unsigned trial X into high H and low L. For a W-bit "
        "divisor D the strict test X>D is H OR (L>D). Compute W-bit L-D in parallel "
        "and select it only on that strict test. Write the leading high dividend "
        "digit with H=0 separately. Preserve the leading quotient bit, all W trailing "
        "digits, per-step truncation, and both zero-divisor guards. No division or modulo."),
    "strict_digit": (
        "For repeated conditional subtraction with strict unsigned X>D, do not replace "
        "the circuit with division. Keep the leading stage and every quotient bit, "
        "including the high quotient bit. Use the carry from X + zero_extended(~D) "
        "where only the W divisor bits are inverted. For X of W+1 bits form a W+2 "
        "bit total and OR the top TWO bits to test X>D. Low W bits plus one give "
        "the subtracted remainder. Select the old low W bits otherwise. Keep every "
        "stage W-bit truncated and retain both zero-divisor output guards."),
    "strict_borrow": (
        "Preserve strict X>D at every stage, including the first test on the high "
        "dividend half. Share widened subtraction with selection. For W+1 bit X and "
        "W bit D, diff={0,X}-{00,D} in W+2 bits. Take iff no borrow AND any of the "
        "low W+1 difference bits is set. Retain only W remainder bits every step. "
        "No / or % substitution. Preserve zero-divisor behavior and quotient width."),
    "iteration_control": (
        "For a single-issue iterative datapath prove whether busy is exactly (count != 0) "
        "after reset and throughout all legal transactions. If so derive it instead of "
        "storing it. Preserve the final iteration, stalled outputs, live sign input, "
        "previous-result handshake, synchronous reset and all intermediate data cycles. "
        "Keep only operand bits actually needed later. Preserve unreset load-only registers "
        "such as a stored negative divisor without adding reset muxes. Factor a single "
        "load enable. Do not change the datapath schedule."),
    "divisor_encoding": (
        "Where a W+1 bit saved negative divisor drives a carry test against a "
        "zero-extended W-bit remainder, save its W low bits and one nonzero flag. "
        "For signed-negative divisor D, low=D, otherwise low=-D modulo 2^W. "
        "The high bit is |D. Use the low W-bit addition with carry and take only "
        "when nonzero AND carry. D=0 never takes. Preserve the original load enable, "
        "unreset storage, last partial shift, live sign and valid handshake. Keep the "
        "original counter and avoid resetting load-only state."),
    "conditional_negate": (
        "For sign-conditioned negation, compute each output bit i as x[i] XOR "
        "(negate AND OR(x[i-1:0])) with bit zero unchanged. This keeps the least "
        "significant set bit and complements higher bits. Use shared prefixes and "
        "preserve the sign source, zero, truncation, live sign changes and cycle latency. "
        "Do not alter the iteration or handshake."),
    "compact_pipeline": (
        "For segmented arithmetic with delayed operand pairs, compute each upper segment's "
        "local sum including its extra carry bit at input, then delay that compact sum instead "
        "of two raw operands. Inject the aligned lower carry at its original stage. Keep each "
        "enabled result slice holding its value across bubbles and preserve reset, output "
        "alignment and throughput. Keep the original slice assignments verbatim and keep "
        "their declared wire widths before widening each sum. Avoid a new full-width carry chain."),
    "storage_writes": (
        "If indexed storage is present, remove writes that only clear invalid entries when "
        "you can prove every subsequent legal read follows an overwrite. Keep control resets "
        "and all externally visible reset/hold behavior exactly. Split per-entry write enables "
        "from reads. Derive transaction validity from current state, never stale registered "
        "flags. Preserve flags on reset if originally unassigned and preserve disabled holds. "
        "For a stack, invalidate via occupancy alone. Leave unreachable words untouched on "
        "pop and reset, and write exactly one word on a successful push. Preserve dataOut "
        "validity and all observable reset outputs."),
    "state_encoding": (
        "For a small stack try one-hot occupancy with one bit for each count, including zero. "
        "Shift only on a permitted push or pop. Decode separate word writes from OLD occupancy "
        "and select the popped word via masked parallel OR. Derive flags from NEXT occupancy. "
        "Use current occupancy for permission, never stale output flags. Reset takes effect only "
        "under its original enable. On reset retain any originally unassigned flag even if the "
        "stack was full. Hold disabled outputs, and avoid clearing invalid words."),
    "carry_reuse": (
        "Look for a comparator feeding a subtraction and selection. Try one widened subtract "
        "with borrow and explicit equality handling. Preserve strict versus non-strict tests, "
        "signedness, exceptional operands and truncation at every stage."),
    "shared_arithmetic": (
        "Merge mutually exclusive add/sub operations by selecting operands and carry-in "
        "before one width-correct operator. Preserve wrap, magnitude, saturation and sign rules."),
    "control_factoring": (
        "Factor common predicates and one-hot enables across mux cones. Preserve priority "
        "and avoid introducing high fanout on the arithmetic path."),
    "parallel_terms": (
        "Shorten the deepest logic by balancing associative terms or predecoding independent "
        "conditions in parallel. Avoid serial priority mux chains and new pipeline stages."),
    "register_enable": (
        "Group registers by identical reset, load and hold conditions. Factor shared "
        "enables without gating clocks. Eliminate redundant storage only after proving "
        "observable outputs, including idle cycles, remain identical."),
    "bit_width": (
        "Derive exact ranges for intermediate values and remove redundant extensions "
        "and overlapping bit computations. Preserve public parameters and overflow bits."),
}


def plan_strategy(profile, best, attempts, *, parent_setup=None):
    """Use original operator counts and current best mapping. A repair keeps its plan."""
    ops = profile.cell_types
    count = lambda *keys: sum(ops.get(k, 0) for k in keys)
    mux = count("$mux", "$pmux", "$bmux")
    arithmetic = count("$add", "$sub")
    comparisons = count("$lt", "$le", "$gt", "$ge")
    seq_fraction = best.seq_area / best.area if best.seq_area is not None and best.area > 0 else None
    facts = {"rtl_mux": mux, "rtl_add_sub": arithmetic, "rtl_order_tests": comparisons,
             "mapped_registers": best.seq_cells, "depth": best.depth,
             "seq_area_pct": round(100 * seq_fraction, 2) if seq_fraction is not None else None}
    choices = []
    if profile.sequential:
        if arithmetic >= 2 and seq_fraction is not None and seq_fraction >= 0.60:
            choices.append("compact_pipeline")
        if count("$memrd", "$memwr", "$mem_v2") or (mux >= 8 and count("$eq") >= 3):
            choices.extend(["storage_writes", "state_encoding"])
    if not profile.sequential and count("$add") and count("$sub") and comparisons and count("$eq"):
        choices.extend(["sign_magnitude", "split_arithmetic", "magnitude_sign"])
    if not profile.sequential and count("$lt", "$gt") >= 3 and count("$sub") >= 3 and mux >= 3:
        choices.extend(["strict_borrow", "strict_split", "strict_digit"])
    if (profile.sequential and count("$xor") and count("$add") >= 4 and mux >= 8
            and count("$sdffe", "$sdff", "$sdffce")):
        choices.extend(["iteration_control", "divisor_encoding", "conditional_negate"])
    if comparisons and count("$sub"):
        choices.append("carry_reuse")
    if arithmetic >= 2:
        choices.append("shared_arithmetic")
    if mux or count("$eq", "$ne"):
        choices.append("control_factoring")
    if profile.sequential:
        choices.append("register_enable")
    choices.extend(["parallel_terms", "bit_width"])
    previous = attempts[-1] if attempts else None
    reason = "structural_priority"
    path = (parent_setup or {}).get("critical_path")
    if not attempts and path and "split_arithmetic" in choices and path["stages"] >= 20:
        choices.remove("split_arithmetic")
        choices.insert(0, "split_arithmetic")
        reason = "long_arithmetic_path"
    if previous:
        reason = previous.status
        if (previous.status in ("TIMING_RISK", "STA_RISK") or
                (previous.metrics and previous.metrics["depth"] > best.depth)):
            priority = ("state_encoding" if "state_encoding" in choices and
                        previous.strategy.get("id") == "storage_writes" else "parallel_terms")
            if previous.strategy.get("id") == "sign_magnitude" and "split_arithmetic" in choices:
                priority = "split_arithmetic"
            if previous.strategy.get("id") == "strict_borrow" and "strict_split" in choices:
                priority = "strict_split"
            if previous.strategy.get("id") == "iteration_control" and "conditional_negate" in choices:
                priority = "conditional_negate"
            choices.remove(priority)
            choices.insert(0, priority)
        elif previous.status == "TIMING_UNKNOWN":
            reason = "unavailable_delay"
        elif previous.deltas.get("seq_cells", 0) > 0 and profile.sequential:
            choices.remove("register_enable")
            choices.insert(0, "register_enable")
    used = Counter(r.strategy.get("id") for r in attempts)
    # Revisit a strategy only after all applicable choices have been attempted.
    selected = min(choices, key=lambda key: (used[key], bool(previous and previous.strategy.get("id") == key)))
    return {"id": selected, "reason": reason, "evidence": facts,
            "instruction": GUIDANCE[selected], "round": used[selected] + 1}


def measure_change(parent, candidate):
    """Positive deltas mean an increase relative to the RTL sent to the model."""
    diff = {}
    for name in ("area", "seq_area", "comb_area", "seq_cells", "cells", "depth", "est_delay_ps"):
        a, b = getattr(parent, name), getattr(candidate, name)
        if a is not None and b is not None:
            diff[name] = round(b - a, 4)
    # Each top_cells map is truncated. Only compare cells present on both sides.
    old, new = parent.top_cells or {}, candidate.top_cells or {}
    diff["common_cell_counts"] = {k: new[k] - old[k] for k in sorted(old.keys() & new.keys())
                                  if new[k] != old[k]}
    return diff


def describe_change(record, baseline, limit):
    m = record.metrics
    if record.status == "NETLIST_DUPLICATE":
        action = "The rewrite mapped to a previously explored circuit."
    elif record.status == "STA_RISK":
        action = "The setup check failed. Reduce critical path delay and fanout."
    elif record.status == "TIMING_RISK":
        action = "Delay exceeds the bound. Shorten serial logic even if area decreased."
    elif record.status == "TIMING_UNKNOWN":
        action = "Timing coverage missing. Do not claim a gain."
    elif m["depth"] > baseline.depth:
        action = "Depth constraint failed. Shorten the critical logic cone."
    elif record.status == "IMPROVED":
        action = "Keep the accepted change when optimizing the new parent."
    elif all(record.deltas.get(k) == 0 for k in ("area", "depth", "cells", "est_delay_ps")):
        action = "Measured totals unchanged. Try a different architecture."
    elif record.deltas.get("seq_cells", 0) > 0:
        action = "Extra registers cost area. Reduce stored width or duplicated state."
    else:
        action = "Area did not beat the parent. Reduce the dominant component."
    return (f"{record.strategy['id']} {record.status}, delta versus {record.parent_id} "
            f"(positive means increase): {record.deltas}. "
            f"delay={m['est_delay_ps']} ps, limit={limit} ps. {action}")
