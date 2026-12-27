"""Small, opt-in RTL proposal families. No archived winners or benchmark lookups."""
import json
import re
from dataclasses import dataclass
from itertools import islice
from pathlib import Path


@dataclass(frozen=True)
class Proposal:
    family: str
    parameters: dict
    rtl: str


def _arithmetic(module, top, src):
    """Infer operand order from subtraction pins, independently of declaration order."""
    ports = module["ports"]
    inputs = [p for p in ports if ports[p]["direction"] == "input"]
    outputs = [p for p in ports if ports[p]["direction"] == "output"]
    if len(inputs) != 2 or len(outputs) != 1 or any(p.get("signed") for p in ports.values()):
        return
    width = len(ports[outputs[0]]["bits"])
    if width < 6 or any(len(p["bits"]) != width or p.get("upto") or p.get("offset") for p in ports.values()):
        return
    ops = [(c["type"], c["connections"]) for c in module["cells"].values()]
    pairs = [(kind, con.get("A"), con.get("B")) for kind, con in ops]
    a, b = inputs
    if ("$sub", ports[b]["bits"][:-1], ports[a]["bits"][:-1]) in pairs:
        a, b = b, a
    left, right = ports[a]["bits"], ports[b]["bits"]
    x, y = left[:-1], right[:-1]
    if not (("$sub", x, y) in pairs and ("$gt", x, y) in pairs
            and (("$add", x, y) in pairs or ("$add", y, x) in pairs)
            and (("$eq", left[-1:], right[-1:]) in pairs or ("$eq", right[-1:], left[-1:]) in pairs)):
        return
    # Only replace a single ANSI module. SAT remains mandatory for every proposal.
    if len(re.findall(r"\bmodule\b", src)) != 1:
        return
    header = re.match(rf"(?s)\s*module\s+{re.escape(top)}\b[^;]*;", src)
    if not header or not re.search(r"\boutput\b", header[0]):
        return
    # Icarus can evaluate $bits(port) too early in a parameter declaration.
    # Retain the actual packed range, including its parameter dependency.
    ranges = re.findall(r"\b(?:input|output)\s+(?:(?:wire|logic|reg)\s+)?"
                        r"\[\s*(\w+(?:\s*-\s*1)?)\s*:\s*0\s*\]", header[0])
    bounds = {re.sub(r"\s+", "", expr) for expr in ranges}
    if len(ranges) < 2 or len(bounds) != 1:
        return
    bound = bounds.pop()
    output = outputs[0]
    names = set(re.findall(r"\b\w+\b", header[0]))
    prefix = ""
    local = "W K x y low sa sb same gt shared minus plus lo cin hi single s nz".split()
    while any(prefix + n in names for n in local):
        prefix += "opt_"
    body = """
    localparam W = @BOUND@;
    wire [W-1:0] x=@A@[W-1:0], y=@B@[W-1:0];
    wire [W-1:0] low;
    wire sa=@A@[W], sb=@B@[W], same=sa==sb;
    wire gt,nz;
    if (W>1) begin : shared
        localparam K=(W>@CUT@) ? @CUT@ : W/2;
        wire [K:0] minus={1'b0,x[K-1:0]}-{1'b0,y[K-1:0]};
        wire [K:0] plus={1'b0,x[K-1:0]}+{1'b0,y[K-1:0]};
        wire [K:0] lo=same ? minus : plus;
        wire cin=lo[K]^same;
        wire [W-K-1:0] hi=x[W-1:K]+(y[W-1:K]^{(W-K){same}})+cin;
        assign low={hi,lo[K-1:0]};
        assign nz=|low;
        assign gt=(x[W-1:K]>y[W-1:K]) || ((x[W-1:K]==y[W-1:K]) && !minus[K] && (|minus[K-1:0]));
    end else begin: single
        assign low=x^y;
        assign nz=|low;
        assign gt=x>y;
    end
    wire s=(same & sa) | ((sa ^ !gt) & !same & nz);
    assign @OUT@={s,low};
endmodule
"""
    if prefix:
        body = re.sub(r"\b(" + "|".join(local) + r")\b", lambda m: prefix + m[0], body)
    body = body.replace("@BOUND@", bound).replace("@A@", a).replace("@B@", b).replace("@OUT@", output)
    center = (width - 3) // 2
    for offset in (0, 2, -2, 1, -1, 4, -4, 3):
        cut = center + offset
        if 0 < cut < width-1:
            yield Proposal("split_add_sub", {"cut": cut}, header[0] + body.replace("@CUT@", str(cut)))


def _fold_signs(src, divisor, width):
    """Capture the sign XOR at load time only if the saved words have no other uses."""
    hi = width - 1
    decl = re.search(rf"\breg\s*\[\s*{hi}\s*:\s*0\s*\]\s*(\w+)\s*,\s*(\w+)\s*;", src)
    if not decl:
        return None
    a, b = decl.groups()
    if any(len(re.findall(rf"\b{name}\b", src)) != count for name, count in ((a, 5), (b, 4))):
        return None
    load = re.search(rf"\b{a}\s*<=\s*(\w+)\s*;\s*{b}\s*<=\s*{divisor}\s*;", src)
    reset = re.search(rf"\b{a}\s*<=\s*0\s*;\s*{b}\s*<=\s*0\s*;", src)
    xor = re.search(rf"\b{a}\[{hi}\]\s*\^\s*{b}\[{hi}\]", src)
    if not (load and reset and xor and src.count(f"{a}[{hi}]") == 2):
        return None
    return (src.replace(decl[0], f"reg {a}, {b};").replace(xor[0], b)
            .replace(f"{a}[{hi}]", a)
            .replace(load[0], f"{a} <= {load[1]}[{hi}];\n            {b} <= {load[1]}[{hi}] ^ {divisor}[{hi}];"))


def _divider(module, src):
    """Recognize the widened negative-divisor load and trial-add idiom conservatively."""
    trial = re.search(r"\bassign\s*\{\s*(\w+)\s*,\s*(\w+)\s*\}\s*=\s*"
                      r"\{\s*1'b0\s*,\s*(\w+)\s*\}\s*\+\s*(\w+)\s*;", src)
    if not trial:
        return
    carry, diff, rem, neg = trial.groups()
    load = re.search(rf"\b{neg}\s*<=\s*\(\s*(\w+)\s*&\s*(\w+)\[(\d+)\]\s*\)\s*\?"
                     r"\s*\{1'b1,\s*\2\}\s*:\s*~\{1'b0,\s*\2\}\s*\+\s*1'b1\s*;", src)
    if not load:
        return
    sign, divisor, high = load.groups()
    w = int(high)+1
    signals = module["netnames"]
    if any(len(signals.get(n, {}).get("bits", [])) != size for n, size in
           ((carry, 1), (diff, w+1), (rem, w), (neg, w+1), (divisor, w), (sign, 1))):
        return
    if any(len(re.findall(rf"\b{name}\b", src)) != 3 for name in (neg, diff)):
        return
    reg = re.search(rf"\breg\s*\[\s*{w}\s*:\s*0\s*\]\s*{neg}\s*;", src)
    wire = re.search(rf"\bwire\s*\[\s*{w}\s*:\s*0\s*\]\s*{diff}\s*;", src)
    mux = re.search(rf"\bassign\s+(\w+)\s*=\s*{carry}\s*\?\s*{diff}\s*:\s*\{{1'b0,\s*{rem}\}}\s*;", src)
    if not (reg and wire and mux) or not signals.get(mux[1], {}).get("bits"):
        return
    selected = signals[mux[1]]["bits"]
    if len(selected) > w:
        consumers = {bit for cell in module["cells"].values() for pin, bits in cell["connections"].items()
                     if cell["port_directions"].get(pin) == "input" for bit in bits}
        consumers.update(bit for port in module["ports"].values()
                         if port["direction"] == "output" for bit in port["bits"])
        if consumers.intersection(selected[w:]):
            return
    # For D=0 both stored words are zero. Otherwise the stored high bit is one,
    # so the old carry-out equals the carry from just the low W bits.
    core = (src.replace(reg[0], f"reg [{w-1}:0] {neg};").replace(wire[0], f"wire [{w-1}:0] {diff};")
            .replace(trial[0], f"assign {{{carry},{diff}}} = {rem} + {neg};"))
    test = f"({sign} & {divisor}[{high}])"
    for fold, mask, xor in [(True, True, True), (False, True, True), (False, False, False),
                            (False, True, False), (True, False, True)]:
        text = _fold_signs(core, divisor, w) if fold else core
        if text is None:
            continue
        rhs = (f"({divisor} ^ {{{w}{{!{test}}}}}) + !{test}" if xor else
               f"{test} ? {divisor} : ~{divisor} + 1'b1")
        text = text.replace(load[0], f"{neg} <= {rhs};")
        if mask:
            text = text.replace(mux[0], f"assign {mux[1]} = ({diff} & {{{w}{{{carry}}}}}) | "
                                f"({rem} & {{{w}{{~{carry}}}}});")
        yield Proposal("narrow_trial_add", {"width": w, "fold_signs": fold,
                                           "masked_select": mask, "xor_negation": xor}, text)


def _shifts(module, profile, src):
    """Reorder independent logical right-shift stages on an unsigned mux network."""
    inputs = [n for n, v in profile.ports.items() if v["direction"] == "input"]
    outputs = [n for n, v in profile.ports.items() if v["direction"] == "output"]
    if len(inputs) != 2 or len(outputs) != 1 or set(profile.cell_types) != {"$mux"}:
        return
    if "#" in src or module.get("parameter_default_values"):
        return
    if any(v.get("signed") or v.get("offset") or v.get("upto") for v in module["ports"].values()):
        return
    data, ctrl = sorted(inputs, key=lambda n: -profile.ports[n]["width"])
    y = outputs[0]
    width = profile.ports[data]["width"]
    n = profile.ports[ctrl]["width"]
    if not 2 <= n <= 8 or width != 1 << n or profile.ports[y]["width"] != width:
        return
    if any(re.fullmatch(r"step\d+", name) for name in profile.ports):
        return
    # Preserve the port order for positional users.
    args = [f"{spec['direction']} [{spec['width']-1}:0] {key}" for key, spec in profile.ports.items()]
    ascending = tuple(range(n))
    orders = [ascending[-1:] + ascending[:-1], ascending[::2] + ascending[1::2],
              ascending, ascending[::-1], ascending[1:] + (0,)]
    for order in dict.fromkeys(orders):
        lines = [f"module {profile.top}({','.join(args)});"]
        prev = data
        for bit in order:
            stage = f"step{bit}"
            lines.append(f"wire [{width-1}:0] {stage}=({ctrl}[{bit}]?({prev} >> {1<<bit}):{prev});")
            prev = stage
        lines.extend([f"assign {y}={prev};", "endmodule"])
        yield Proposal("shift_order", {"order": list(order)}, "\n".join(lines)+"\n")


def _rounding(cfg, profile, src):
    """Factor guard/sticky rounding and split the incrementer. Keep the original sign and zero logic."""
    if len(cfg.formal_input_values) != 1 or profile.cell_types.get("$pmux", 0) < 2:
        return
    mode, domain = next(iter(cfg.formal_input_values.items()))
    if set(domain) != set(range(5)) or profile.ports.get(mode, {}).get("width") != 3:
        return
    inc = re.search(r"\bassign\s+(\w+)\s*=\s*(\w+)\s*\+\s*(\w+)\s*;", src)
    direct = re.search(r"\(\s*\|\s*(\w+)\s*\)\s*&\s*(\w+)\s*;", src)
    if not inc or not direct:
        return
    out, value, flag = inc.groups()
    sticky, sign = direct.groups()
    width = re.search(rf"\binput\s+(?:wire\s+)?\[\s*(\w+)\s*-\s*1\s*:\s*0\s*\]\s*{value}\b", src)
    start = re.search(rf"\breg\s+{flag}\s*;\s*always\s*@\s*\(\s*\*\s*\)\s*begin\s+case\s*\(\s*{mode}\s*\)", src)
    if not start or not width or start.start() >= inc.start():
        return
    specs = profile.ports
    if (out not in specs or value not in specs or specs[out]["width"] != specs[value]["width"]
            or specs.get(sticky, {}).get("width") != 2 or specs.get(sign, {}).get("width") != 1):
        return
    head, tail = src[:start.start()], src[inc.end():]
    names = set(re.findall(r"\b\w+\b", head + tail))
    if names.intersection(("m", "s", "r", "a", "parts", "c")):
        return
    for split in (2, 6, 16):
        logic = f"""
    wire [2:0] m={mode};
    wire r={sticky}[1], s={sticky}[0], a={value}[0];
    wire {flag}=(m<=4) ? ((r & ((m==4) | ((m==0)&(s|a)))) |
                         ((r|s) & ({sign} ? (m==2) : (m==3)))) : 1'bx;
    if ({width[1]}>{split}) begin: parts
        wire c;
        assign {{c,{out}[{split-1}:0]}}={{1'b0,{value}[{split-1}:0]}}+{flag};
        assign {out}[{width[1]}-1:{split}]={value}[{width[1]}-1:{split}]+c;
    end else assign {out}={value}+{flag};
"""
        yield Proposal("round_increment", {"cut": split}, head.rstrip()+"\n"+logic+tail)


def _strict_divider(module, profile, src):
    """Find a leading high-half trial and one strict subtraction per remaining bit."""
    ports = module["ports"]
    ins = [name for name, port in ports.items() if port["direction"] == "input"]
    outs = [name for name, port in ports.items() if port["direction"] == "output"]
    if len(ins) != 2 or len(outs) != 2 or module.get("parameter_default_values"):
        return
    if any(v.get("signed") or v.get("offset") or v.get("upto") for v in ports.values()):
        return
    a, b = sorted(ins, key=lambda n: -len(ports[n]["bits"]))
    w = len(ports[b]["bits"])
    if not 4 <= w <= 32 or any(len(ports[n]["bits"]) != 2*w for n in [a, *outs]):
        return
    if set(ports).intersection(("x", "q", "l", "diff")) or any(re.fullmatch(r"r\d+", n) for n in ports):
        return
    header = re.match(rf"(?s)\s*module\s+{re.escape(profile.top)}\b[^;]*;", src)
    if not header or "output" not in header[0] or "#" in header[0]:
        return
    cells = list(module["cells"].values())
    divisor = ports[b]["bits"]
    checks = [cell["connections"] for cell in cells if cell["type"] == "$lt"]
    if (len(checks) != w+1 or profile.cell_types.get("$sub") != w+1 or
            any(c["A"] not in (divisor, divisor + ["0"]) for c in checks)
            or not any(c["B"] == ports[a]["bits"][w:] for c in checks)):
        return
    # Infer quotient and remainder from zero-extended output muxes.
    lengths = {}
    for name in outs:
        for cell in cells:
            mux = cell["connections"]
            if (cell["type"] == "$mux" and mux["Y"] == ports[name]["bits"]
                    and mux["A"] == ["0"] * (2*w)):
                lengths[sum(isinstance(bit, int) for bit in mux["B"])] = name
    if set(lengths) != {w, w+1}:
        return
    for borrow, split in [({0, w}, {1 + w//2}), ({0, w}, set()), ({0, w}, {w//2})]:
        lines = [header[0], f"    wire [{w-1}:0] r{w+1}={a}[{2*w-1}:{w}];", f"    wire [{w}:0] q;"]
        for i in reversed(range(w+1)):
            trial = f"{{1'b0,r{w+1}}}" if i == w else f"{{r{i+1},{a}[{i}]}}"
            # When the extra trial bit is set, the trial always exceeds the divisor.
            test = f"(x>{{1'b0,{b}}})"
            if i in borrow:
                test = f"x[{w}] | (!diff[{w}] && (l!={b}))"
            elif i in split:
                high, low = f"[{w-1}:{w//2}]", f"[{w//2-1}:0]"
                test = (f"x[{w}] | ((l{high}>{b}{high}) || "
                        f"((l{high}=={b}{high}) && (l{low}>{b}{low})))")
            lines.append(f"""    wire [{w-1}:0] r{i};
    if (1) begin: digit{i}
        wire [{w}:0] x={trial};
        wire [{w-1}:0] l=x[{w-1}:0];
        wire [{w}:0] diff={{1'b0,l}}-{{1'b0,{b}}};
        assign q[{i}]={test};
        assign r{i}=q[{i}] ? diff[{w-1}:0] : l;
    end""")
        lines.extend([f"    assign {lengths[w+1]}=(|{b})?{{{w-1}'d0,q}}:{2*w}'b0;",
                      f"    assign {lengths[w]}=(|{b})?{{{w}'d0,r0}}:{2*w}'b0;", "endmodule"])
        yield Proposal("strict_digit_mix", {"borrow": sorted(borrow), "split": sorted(split)},
                       "\n".join(lines)+"\n")


def proposals(cfg, profile, design_json, limit):
    if not limit or len(cfg.sources) != 1 or cfg.defines or cfg.include_dirs:
        return []
    module = json.loads(Path(design_json).read_text(encoding="utf8"))["modules"][cfg.top]
    src = Path(cfg.sources[0]).read_text(encoding="utf8")
    if profile.sequential:
        if not cfg.protocol_testbench:
            return []
        options = _divider(module, src)
    elif set(profile.cell_types) == {"$mux"} and not cfg.formal_input_values:
        options = _shifts(module, profile, src)
    elif cfg.formal_input_values:
        options = _rounding(cfg, profile, src)
    elif profile.cell_types.get("$lt", 0) >= 5:
        options = _strict_divider(module, profile, src)
    else:
        options = _arithmetic(module, cfg.top, src)
    return list(islice(options, limit))
