"""Shared stimulus and verification contracts for the pinned demo."""
from pathlib import Path


def demo_contract(name):
    if name == "fp_round":
        return {"formal_input_values": {"rnd_mode_i": [0, 1, 2, 3, 4]}}
    lengths = {"accu": 24, "lifo": 150, "adder64": 24, "radix2_div": 87}
    if name not in lengths:
        return {}
    tb = Path(__file__).resolve().parents[1] / "benchmarks" / "protocols" / f"{name}.v"
    contract = {"protocol_testbench": str(tb), "protocol_steps": lengths[name]}
    if name == "adder64":
        contract["parameter_checks"] = [{"DATA_WIDTH": 4*w, "STG_WIDTH": w} for w in (15, 20)]
    if name == "lifo":
        contract["output_valid_markers"] = {"dataOut": "__valid_data"}
    return contract


def substitute(source, before, after, count=1):
    if source.count(before) != count:
        raise ValueError(f"Expected {count} occurrences of {before!r}")
    return source.replace(before, after)


def adapt_stimulus(name, upstream, destination):
    text = upstream.read_text(encoding="utf-8")
    declarations = "reg __sample = 0;\n  reg __done = 0;"
    sample = "#1; __sample = 1; #1; __sample = 0;"
    tick = "#5; clk = 1'b1; #5; clk = 1'b0;"
    sampled_tick = f"#5; clk = 1'b1; {sample} #3; clk = 1'b0;"
    if name == "lifo":
        declarations += "\n  reg __valid_data = 0;"
        text = substitute(text, tick, sampled_tick, 3)
        text = substitute(text, f"repeat (2) begin {sampled_tick} end",
                          f"repeat (2) begin {tick} end")
        text = substitute(text, f"RW = 1'b0;\n        {sampled_tick}",
                          f"RW = 1'b0; __valid_data = 0;\n        {sampled_tick}")
        text = substitute(text, "RW = 1'b1;", "RW = 1'b1; __valid_data = 1;")
    elif name == "radix2_div":
        text = substitute(text, tick, sampled_tick, 5)
        text = substitute(text, f"repeat (2) begin {sampled_tick} end",
                          f"repeat (2) begin {tick} end")
        text = substitute(text, "cyc < 16 && !res_valid", "cyc < 12")
    elif name in ("adder64", "accu"):
        text = substitute(text, tick, sampled_tick)
        text = substitute(text, "#10;", f"repeat (3) begin {tick} end")
        if name == "adder64":
            text = substitute(text, "i_en = (k[1:0] != 2'b11);",
                              "i_en = (k[1:0] != 2'b11);\n"
                              "      if (k < 3) begin adda = (64'h1 << (16*(k+1)))-1; addb = 1; end")
        else:
            text = substitute(text, "valid_in = rnd[8];",
                              f"valid_in = rnd[8];\n      if (k == 2) begin rst_n = 0; "
                              f"{tick} rst_n = 1; end")
    else:
        text = substitute(text, "      #10;", f"      #1; {sample} #7;")
        if name == "barrel":
            text = substitute(text, "k < 2000", "k < 2048")
            text = substitute(text, "in = rnd[7:0];", "in = k[7:0];")
            text = substitute(text, "ctrl = rnd[10:8];", "ctrl = k[10:8];")
        elif name == "fp_round":
            text = substitute(text, "effective_subtraction_i = rnd[30];",
                              "effective_subtraction_i = rnd[30];\n"
                              "      if (k < 80) begin rnd_mode_i = k/16; round_sticky_bits_i = k[3:2];\n"
                              "        abs_value_i = {23'd0,k[0]}; sign_i = k[1];\n"
                              "        effective_subtraction_i = k[1] ^ k[0]; end")
        elif name == "div16":
            text = substitute(text, "B = 8'd0;", "B = 8'd0;\n"
                              "      if (k == 0) begin A = 16'h0100; B = 8'd1; end\n"
                              "      if (k == 1) begin A = 16'hffff; B = 8'd0; end")
        elif name == "fixed_sub":
            text = substitute(text, "b = rnd;", "b = rnd;\n"
                              "      if (k == 0) begin a = 0; b = 0; end\n"
                              "      if (k == 1) begin a = 32'hffffffff; b = 32'h7fffffff; end")
    text = substitute(text, "module tb;", "module tb;\n  " + declarations)
    text = substitute(text, "$dumpvars(1, dut);", "$dumpvars(1, dut);\n"
                      "    $dumpvars(1, __sample, __done"
                      + (", __valid_data" if name == "lifo" else "") + ");")
    text = substitute(text, "$finish;", "__done = 1; #1; $finish;")
    destination.write_text(text, encoding="utf-8")
