"""Finite simulation evidence with explicit sampling; never a formal proof."""
from pathlib import Path
from vcd.reader import TokenKind, tokenize
from .analysis import analyze
from .models import PipelineError, ValidationResult
from .runner import run_tool
from .stimulus import make_tb
from .storage import write_json


def read_wave(path):
    scope, declarations, values, frames = [], {}, {}, []
    tick, scale = 0, None
    def flush():
        frames.append((tick, dict(values)))
    with Path(path).open("rb") as stream:
        for token in tokenize(stream):
            kind = token.kind
            if kind == TokenKind.SCOPE:
                scope.append(token.scope.ident)
            elif kind == TokenKind.UPSCOPE:
                scope.pop()
            elif kind == TokenKind.TIMESCALE:
                units = {"s": 10**15, "ms": 10**12, "us": 10**9,
                         "ns": 10**6, "ps": 10**3, "fs": 1}
                scale = token.timescale.magnitude.value * units[token.timescale.unit.value]
            elif kind == TokenKind.VAR:
                var = token.var
                declarations[".".join(scope + [var.reference])] = (var.id_code, var.size)
            elif kind == TokenKind.CHANGE_TIME:
                flush()
                tick = token.time_change
            elif kind == TokenKind.CHANGE_SCALAR:
                change = token.scalar_change
                values[change.id_code] = change.value.lower()
            elif kind == TokenKind.CHANGE_VECTOR:
                change = token.vector_change
                values[change.id_code] = (bin(change.value)[2:] if isinstance(change.value, int)
                                          else change.value.lower())
        flush()
    if scale is None:
        raise ValueError("VCD has no timescale")
    merged = dict(frames)
    return declarations, [(t * scale, v) for t, v in sorted(merged.items())]


def bits(frame, declarations, name):
    code, width = declarations[name]
    val = frame.get(code, "x")
    fill = val[0] if val[0] in "xz" else "0"
    return val.rjust(width, fill)[-width:]


def sampled_wave(cfg, profile, vcd):
    declarations, frames = read_wave(vcd)
    base = cfg.tb_module
    required = [base + ".__sample", base + ".__done"]
    required += [base + ".dut." + n for n in profile.ports]
    missing = [n for n in required if n not in declarations]
    if missing:
        raise ValueError("Missing VCD declarations: " + ", ".join(missing))
    previous_sample, previous_clock = "0", None
    samples, edge_times = [], []
    last_sample_edge = None
    reset_seen = cfg.reset is None
    reset_released = cfg.reset is None
    for timestamp, frame in frames:
        marker = bits(frame, declarations, base + ".__sample")
        if cfg.clock:
            clock = bits(frame, declarations, base + ".dut." + cfg.clock)
            pair = ("0", "1") if cfg.clock_edge == "posedge" else ("1", "0")
            if (previous_clock, clock) == pair:
                edge_times.append(timestamp)
            previous_clock = clock
        if cfg.reset:
            reset = bits(frame, declarations, base + ".dut." + cfg.reset)
            reset_seen |= reset == str(cfg.reset_active)
            reset_released |= reset_seen and reset == str(1 - cfg.reset_active)
        if marker == "1" and previous_sample != "1":
            if not reset_released:
                raise ValueError("Sample occurred before reset release")
            if cfg.clock and (not edge_times or timestamp <= edge_times[-1]):
                raise ValueError("Sample must follow a real clock edge")
            if cfg.clock and last_sample_edge == edge_times[-1]:
                raise ValueError("Each sample requires a new active clock edge")
            if cfg.clock:
                last_sample_edge = edge_times[-1]
            snapshot = {n: bits(frame, declarations, base + ".dut." + n)
                        for n in profile.ports}
            if any(set(v) - {"0", "1"} for v in snapshot.values()):
                raise ValueError("Unknown/high-impedance value in sampled ports")
            samples.append((timestamp, snapshot))
        previous_sample = marker
    if len(samples) < cfg.steps:
        raise ValueError(f"Too few valid samples: {len(samples)} < {cfg.steps}")
    if cfg.clock and len(edge_times) < len(samples):
        raise ValueError("Insufficient active clock edges")
    if not reset_seen or not reset_released:
        raise ValueError("Reset assertion/release was not observed")
    if not frames or bits(frames[-1][1], declarations, base + ".__done") != "1":
        raise ValueError("Testbench completion marker missing")
    return samples


def compare_samples(profile, gold, candidate):
    if len(gold) != len(candidate):
        return ValidationResult("MISMATCH", "Sample counts differ")
    for index, ((tg, g), (tc, c)) in enumerate(zip(gold, candidate)):
        if tg != tc:
            return ValidationResult("INCONCLUSIVE", "Sampling schedules differ")
        for name, port in profile.ports.items():
            if g[name] != c[name]:
                status = "MISMATCH" if port["direction"] == "output" else "INCONCLUSIVE"
                return ValidationResult(status, f"sample {index}, {name}: {g[name]} != {c[name]}", index)
    return ValidationResult("PASS", "Finite sampled simulation matched", len(gold), "SIM_PASS")


def simulate(cfg, profile, sources, workdir, timeout, seed=None):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    tb, vcd, executable = workdir / "tb.v", workdir / "wave.vcd", workdir / "sim.vvp"
    # Icarus rejects non-ASCII $dumpfile strings; the simulator's cwd is workdir.
    tb.write_text(make_tb(cfg, profile, vcd.name, seed=seed), encoding="utf-8")
    argv = [cfg.iverilog, "-g2012", "-s", cfg.tb_module, "-o", str(executable)]
    argv += ["-I" + p for p in cfg.include_dirs]
    argv += ["-D" + k + "=" + str(v) for k, v in cfg.defines.items()]
    argv += [str(tb), *sources]
    result = run_tool(argv, workdir, timeout(), "compile")
    if result.status != "OK":
        raise PipelineError("SIM_COMPILE_ERROR" if result.status != "TIMEOUT" else "TIMEOUT",
                            result.stderr[-2000:])
    result = run_tool([cfg.vvp, executable], workdir, timeout(), "simulate")
    if result.status != "OK":
        raise PipelineError("SIM_ERROR" if result.status != "TIMEOUT" else "TIMEOUT",
                            result.stderr[-2000:])
    return sampled_wave(cfg, profile, vcd)


def validate(cfg, profile, candidate_sources, workdir, timeout, seed=None):
    workdir = Path(workdir)
    try:
        candidate_profile = analyze(cfg, candidate_sources, workdir / "interface", timeout())
        if candidate_profile.ports != profile.ports:
            result = ValidationResult("INTERFACE_ERROR", "Port names, directions, widths or signedness differ")
        else:
            gold = simulate(cfg, profile, cfg.sources, workdir / "gold", timeout, seed)
            candidate = simulate(cfg, profile, candidate_sources, workdir / "candidate", timeout, seed)
            result = compare_samples(profile, gold, candidate)
    except PipelineError as exc:
        result = ValidationResult(exc.status, str(exc))
    except (OSError, ValueError, KeyError) as exc:
        result = ValidationResult("INCONCLUSIVE", str(exc))
    write_json(workdir / "validation.json", result)
    return result
