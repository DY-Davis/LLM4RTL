"""Sampled simulation with optional directed protocols and combinational SAT."""
from dataclasses import replace
from .quality import check_comb_equivalence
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


def sampled_wave(cfg, profile, vcd, *, allow_unknown_outputs=False):
    declarations, frames = read_wave(vcd)
    base = cfg.tb_module
    required = [base + ".__sample", base + ".__done"]
    required += [base + ".dut." + n for n in profile.ports]
    for name, marker in cfg.output_valid_markers.items():
        if profile.ports.get(name, {}).get("direction") != "output":
            raise ValueError(f"Validity marker configured for non-output: {name}")
        required.append(base + "." + marker)
    missing = [n for n in required if n not in declarations]
    if missing:
        raise ValueError("Missing VCD declarations: " + ", ".join(missing))
    if any(declarations[base + "." + m][1] != 1 for m in cfg.output_valid_markers.values()):
        raise ValueError("Output validity markers must be one bit")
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
            for name, marker in cfg.output_valid_markers.items():
                valid = bits(frame, declarations, base + "." + marker)
                if valid not in ("0", "1"):
                    raise ValueError(f"Unknown output validity for {name} at {timestamp} fs")
                if valid == "0":
                    snapshot[name] = None
            for name, value in snapshot.items():
                if value is not None and set(value) - {"0", "1"}:
                    if allow_unknown_outputs and profile.ports[name]["direction"] == "output":
                        continue
                    raise ValueError(f"Unknown/high-impedance value in sampled ports: "
                                     f"{name}={value} at sample {len(samples)}, {timestamp} fs")
            samples.append((timestamp, snapshot))
        previous_sample = marker
    if len(samples) < cfg.steps:
        raise ValueError(f"Too few valid samples: {len(samples)} < {cfg.steps}")
    for name in cfg.output_valid_markers:
        if not any(snapshot[name] is not None for _, snapshot in samples):
            raise ValueError(f"No valid samples for {name}")
    if cfg.clock and len(edge_times) < len(samples):
        raise ValueError("Insufficient active clock edges")
    if not reset_seen or not reset_released:
        raise ValueError("Reset assertion/release was not observed")
    if not frames or bits(frames[-1][1], declarations, base + ".__done") != "1":
        raise ValueError("Testbench completion marker missing")
    return samples


def compare_samples(profile, gold, candidate):
    if len(gold) != len(candidate):
        return ValidationResult("INCONCLUSIVE", "Sample counts differ")
    inputs = [name for name, port in profile.ports.items() if port["direction"] == "input"]
    outputs = [name for name, port in profile.ports.items() if port["direction"] == "output"]
    for index, ((tg, g), (tc, c)) in enumerate(zip(gold, candidate)):
        if tg != tc:
            return ValidationResult("INCONCLUSIVE", "Sampling schedules differ")
        for name in inputs:
            if g[name] != c[name]:
                return ValidationResult("INCONCLUSIVE", f"sample {index}, {name}: inputs differ", index)
        for name in outputs:
            if (g[name] is None) != (c[name] is None):
                return ValidationResult("INCONCLUSIVE", f"sample {index}, {name}: validity differs", index)
    for index, ((tg, g), (_, c)) in enumerate(zip(gold, candidate)):
        for name in outputs:
            if g[name] != c[name]:
                status = "CANDIDATE_UNKNOWN" if set(c[name]) & {"x", "z"} else "MISMATCH"
                trace = []
                for prior in range(max(0, index - 4), index + 1):
                    timestamp, reference = gold[prior]
                    actual = candidate[prior][1]
                    trace.append({"sample": prior, "time_fs": timestamp,
                                  "inputs": {key: reference[key] for key in inputs},
                                  "reference": reference[name], "candidate": actual[name]})
                return ValidationResult(status, f"sample {index} ({tg} fs), {name}: "
                                        f"expected {g[name]}, candidate {c[name]}", index,
                                        counterexample={"port": name, "trace": trace})
    return ValidationResult("PASS", "Finite sampled simulation matched", len(gold), "SIM_PASS")


def simulate(cfg, profile, sources, workdir, timeout, seed=None, *, allow_unknown_outputs=False):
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
    return sampled_wave(cfg, profile, vcd, allow_unknown_outputs=allow_unknown_outputs)


def validate(cfg, profile, candidate_sources, workdir, timeout, seed=None):
    workdir = Path(workdir)
    try:
        candidate_profile = analyze(cfg, candidate_sources, workdir / "interface", timeout())
        if candidate_profile.ports != profile.ports:
            result = ValidationResult("INTERFACE_ERROR", "Port names, directions, widths or signedness differ")
        else:
            try:
                gold = simulate(cfg, profile, cfg.sources, workdir / "gold", timeout, seed)
            except (PipelineError, OSError, ValueError, KeyError) as exc:
                status = getattr(exc, "status", None)
                if status not in ("TIMEOUT", "BUDGET_EXHAUSTED"):
                    status = "INCONCLUSIVE"
                result = ValidationResult(status, f"Reference simulation: {exc}")
            else:
                candidate = simulate(cfg, profile, candidate_sources, workdir / "candidate", timeout,
                                     seed, allow_unknown_outputs=True)
                result = compare_samples(profile, gold, candidate)
    except PipelineError as exc:
        result = ValidationResult(exc.status, str(exc))
    except (OSError, ValueError, KeyError) as exc:
        result = ValidationResult("INCONCLUSIVE", str(exc))
    write_json(workdir / "validation.json", result)
    return result


def run_protocol(cfg, profile, sources, workdir, timeout, seed=None):
    directed = replace(cfg, testbench=cfg.protocol_testbench, steps=cfg.protocol_steps)
    return validate(directed, profile, sources, workdir, timeout, seed)


def verify_candidate(cfg, profile, sources, workdir, timeout, seed=None, *, sat_timeout=None):
    """Run independent checks after simulation, including the selected candidate's remap pass."""
    workdir = Path(workdir)
    result = validate(cfg, profile, sources, workdir, timeout, seed)
    if result.status != "PASS":
        return result
    if profile.sequential and cfg.protocol_testbench:
        check = run_protocol(cfg, profile, sources, workdir / "protocol", timeout, seed)
        result.protocol_status = check.status
        result.protocol_samples = check.samples
        if check.status != "PASS":
            result.status = check.status
            result.validation_level = "INCONCLUSIVE"
            result.message = "Protocol: " + check.message
            result.counterexample = check.counterexample
        else:
            result.validation_level = "PROTOCOL_PASS"
            result.message = "Sampled and directed protocol simulations matched"
    elif not profile.sequential and list(sources) != list(cfg.sources):
        for name, values in cfg.formal_input_values.items():
            port = profile.ports.get(name, {})
            if port.get("direction") != "input" or any(v >= 1 << port["width"] for v in values):
                raise PipelineError("CONFIG_ERROR", "Formal domain does not fit an input port")
        check = check_comb_equivalence(cfg, cfg.sources, sources, workdir / "formal", sat_timeout or timeout)
        result.formal_status = check["formal_status"]
        if result.formal_status == "PROVEN":
            result.validation_level = "FORMAL_PASS"
            result.message = "SAT proved equivalence over the configured domain"
        else:
            result.status = {"FAILED": "FORMAL_FAIL", "TIMEOUT": "FORMAL_TIMEOUT",
                             "UNKNOWN": "FORMAL_UNKNOWN"}[result.formal_status]
            result.validation_level = "INCONCLUSIVE"
            result.message = result.status + ": " + check.get("witness", "Equivalence unconfirmed")
    if result.status == "PASS":
        for index, override in enumerate(cfg.parameter_checks):
            # The primary external bench is specialized to its original port widths.
            params = {**cfg.parameters, **override}
            variant = replace(cfg, parameters=params, parameter_checks=[], testbench=None,
                              protocol_testbench=None, output_valid_markers={})
            folder = workdir / f"parameters-{index}"
            specialized = analyze(variant, variant.sources, folder / "reference", timeout())
            check = validate(variant, specialized, sources, folder, timeout, seed)
            result.parameter_results.append({"parameters": params, "status": check.status,
                                             "samples": check.samples})
            if check.status != "PASS":
                result.status = check.status
                result.validation_level = "INCONCLUSIVE"
                result.message = f"Parameter check {params}: {check.message}"
                result.counterexample = check.counterexample
                break
    write_json(workdir / "validation.json", result)
    return result
