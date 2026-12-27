"""Supplementary, implementation-specific state relation proofs on the published winners."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import argparse


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def instrument(src, case, gold):
    extra = ""
    if case == 5:
        relation = "count"
    if case == 6:
        # The reference clears a popped word. Inactive words do not contribute.
        src, n = re.subn(r"output\s+reg\s*\[3:0\]\s*dataOut", "output wire [3:0] observed", src)
        if n != 1:
            raise ValueError("Expected the LIFO dataOut declaration")
        src = src.replace(");", ");\n    reg [3:0] dataOut;", 1)
        extra = """
    reg live;
    always @(posedge clk)
        if (EN) live <= Rst || (RW && SP < 4);
    assign observed = live ? dataOut : 4'b0;
"""
        valid = "(SP <= 4)" if gold else "1'b1"
        words = [f"(SP <= {i} ? stack_mem[{i}] : 4'b0)" for i in range(4)]
        relation = "SP,live," + valid + "," + ",".join(words)
    if case == 7:
        cells = ["stage1", "stage2", "stage3", "c1", "c2", "c3", "c4",
                 "s1", "s2", "s3", "s4", "s1_ff1", "s1_ff2", "s1_ff3",
                 "s2_ff1", "s2_ff2", "s3_ff1"]
        for i in range(2, 5):
            for j in range(1, i):
                tail = f"{i}_ff{j}"
                cells.append(f"({{1'b0,a{tail}}}+{{1'b0,b{tail}}})" if gold else "a" + tail)
        relation = ",".join(cells)
    if case == 8:
        signs = "dividend_save[7], (dividend_save[7]^divisor_save[7])" if gold else "dividend_save,divisor_save"
        word = "NEG_DIVISOR" if gold else "{(|NEG_DIVISOR), NEG_DIVISOR}"
        relation = f"SR, cnt, start_cnt, {signs}, (start_cnt ? {word} : 9'd0)"
    if src.count("endmodule") != 1:
        raise ValueError("Expected a single module")
    src = src.replace(");", ", output wire [511:0] relation);", 1)
    return src.replace("endmodule", extra + "\n    assign relation = {" + relation + "};\nendmodule")


def prove(case, gold_path, candidate_path, work, width=None, negative=False):
    work.mkdir(exist_ok=True, parents=True)
    commands = []
    for role, path in (("gold", gold_path), ("gate", candidate_path)):
        src = instrument(path.read_text(), case, role == "gold")
        top = re.search(r"module\s+(\w+)", src)[1]
        if role == "gate" and negative:
            old, new = {5: ("count + 2'd1", "count + 2'd0"),
                        6: ("dataOut = stack_mem[SP];", "dataOut = ~stack_mem[SP];"),
                        7: ("o_en <= stage3;", "o_en <= ~stage3;"),
                        8: ("data_go ? 1'b0", "data_go ? 1'b1")}[case]
            if src.count(old) != 1:
                raise ValueError(f"Cannot apply control mutation to {old}")
            src = src.replace(old, new)
        (work/f"{role}.v").write_text(src)
        commands.append(f"read_verilog -sv {role}.v")
        if width:
            commands.append(f"chparam -set DATA_WIDTH {4*width} -set STG_WIDTH {width} {top}")
        commands.extend([f"prep -top {top} -flatten", "memory_map", "async2sync", "opt",
                         f"rename {top} {role}", f"design -stash {role}_d"])
    init = {5: "-set-at 1 in_rst_n 0", 7: "-set-at 1 in_rst_n 0", 8: "-set-at 1 in_rst 1",
            6: "-set-at 1 in_EN 1 -set-at 1 in_Rst 1 -set-at 2 in_EN 1 -set-at 2 in_Rst 0"}[case]
    steps = 3 if case == 6 else 2
    sat = "sat -set-def-inputs -set-init-def -prove trigger 0 -show-inputs"
    commands.extend(["design -copy-from gold_d -as gold gold", "design -copy-from gate_d -as gate gate",
                     "miter -equiv -flatten gold gate miter", "hierarchy -top miter", "opt_clean", "check -assert",
                     f"sat -seq {steps} -set-def-inputs -set-init-def {init} miter",
                     "sat -seq 2 -set-def-inputs -set-init-def -set-at 1 trigger 0 miter",
                     f"{sat} -seq {steps} {init} -prove-skip {steps-1} miter",
                     f"{sat} -seq 2 -set-at 1 trigger 0 -prove-skip 1 miter"])
    (work/"verify.ys").write_text("\n".join(commands)+"\n")
    cmd = subprocess.run(["yosys", "-Q", "-s", "verify.ys"], cwd=work, capture_output=True,
                         text=True, timeout=100)
    (work/"yosys.log").write_text(cmd.stdout + cmd.stderr)
    if cmd.returncode:
        raise RuntimeError(cmd.stderr[-400:])
    checks = re.findall(r"SAT proof finished .*: (SUCCESS|FAIL)!", cmd.stdout)
    print(work.name, checks, flush=True)
    witnesses = cmd.stdout.count("SAT solving finished - model found:")
    if witnesses != 2 or checks != ["SUCCESS", "FAIL" if negative else "SUCCESS"]:
        raise RuntimeError(f"Unexpected proof or unsatisfiable assumptions in {work}")
    return dict(case=case, stage_width=width, mutation=negative, satisfiable_checks=witnesses, gold=sha(gold_path),
                candidate=sha(candidate_path), base=checks[0], step=checks[1],
                instrumented_gate=sha(work/"gate.v"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rtl", type=Path, help="Directory with selected case5.v through case8.v")
    parser.add_argument("out", type=Path, help="New evidence directory")
    args = parser.parse_args()
    rtl, out = args.rtl, args.out
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    for i in (5, 6, 8, 7):
        for w in ([None, 15, 20] if i == 7 else [None]):
            for neg in ([False] if w else [False, True]):
                folder = f"case{i}" + (f"-{w}" if w else "") + ("-mutant" if neg else "")
                rows.append(prove(i, Path(f"third_party/opti_demo/case/case{i}/rtl.v"),
                                  rtl/f"case{i}.v", out/folder, w, neg))
    (out/"evidence.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
