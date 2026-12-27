import random


def make_tb(cfg, profile, vcd_path, seed=None):
    if cfg.testbench:
        from pathlib import Path
        text = Path(cfg.testbench).read_text(encoding="utf-8")
        if "__VCD__" not in text:
            raise ValueError("External TB requires __VCD__ and __sample/__done markers")
        return text.replace("__VCD__", str(vcd_path)).replace(
            "__SEED__", str(cfg.seed if seed is None else seed))
    ports = profile.ports
    ins = [n for n, p in ports.items() if p["direction"] == "input"]
    outs = [n for n, p in ports.items() if p["direction"] == "output"]
    if not outs:
        raise ValueError("No observable outputs")
    lines = [chr(96) + "timescale 1ns/1ps", f"module {cfg.tb_module};",
             "reg __sample = 0;", "reg __done = 0;"]
    for n, p in ports.items():
        kind = "reg" if p["direction"] == "input" else "wire"
        lines.append(f"{kind} [{p['width']-1}:0] {n};")
    params = ""
    if cfg.parameters:
        params = "#(" + ", ".join(f".{n}({v})" for n, v in cfg.parameters.items()) + ")"
    lines.append(f"{cfg.top} {params} dut (" +
                 ", ".join(f".{n}({n})" for n in ports) + ");")
    lines += ["initial begin", f'$dumpfile("{vcd_path}");', f"$dumpvars(0, {cfg.tb_module});"]
    idle = 0 if cfg.clock_edge == "posedge" else 1
    for n in ins:
        val = idle if n == cfg.clock else cfg.reset_active if n == cfg.reset else 0
        lines.append(f"{n} = {val};")
    if cfg.clock:
        for _ in range(cfg.reset_cycles):
            lines.extend([f"#5 {cfg.clock} = {1-idle};", f"#5 {cfg.clock} = {idle};"])
    else:
        lines.append("#10;")
    if cfg.reset:
        lines.append(f"{cfg.reset} = {1-cfg.reset_active};")
    rng = random.Random(cfg.seed if seed is None else seed)
    data_inputs = [n for n in ins if n not in (cfg.clock, cfg.reset)]
    for step in range(cfg.steps):
        for index, n in enumerate(data_inputs):
            width = ports[n]["width"]
            mask = (1 << width) - 1
            values = [0, mask, 1, 1 << (width-1), mask >> 1, 1 << (step % width)]
            value = values[step] if step < len(values) else rng.getrandbits(width)
            if step >= 6 and index % 2:
                value ^= mask
            lines.append(f"{n} = {width}'h{value:x};")
        lines.append(f"#5 {cfg.clock} = {1-idle};" if cfg.clock else "#5;")
        lines += ["#1 __sample = 1;", "#1 __sample = 0;"]
        lines.append(f"#3 {cfg.clock} = {idle};" if cfg.clock else "#3;")
    lines += ["__done = 1;", "#1;", "$finish;", "end", "endmodule"]
    return "\n".join(lines) + "\n"
