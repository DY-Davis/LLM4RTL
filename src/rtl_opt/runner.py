import os
import signal
import subprocess
import time
from pathlib import Path
from .models import ToolResult


def run_tool(argv, workdir, timeout, label):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    status, code, out, err = "ERROR", -1, "", ""
    try:
        proc = subprocess.Popen([str(a) for a in argv], cwd=workdir,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace",
                                start_new_session=(os.name != "nt"))
        try:
            out, err = proc.communicate(timeout=max(0.01, timeout))
            code = proc.returncode
            status = "OK" if code == 0 else "ERROR"
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            status, code = "TIMEOUT", -1
    except OSError as exc:
        err = str(exc)
    (workdir / f"{label}.stdout.log").write_text(out, encoding="utf-8")
    (workdir / f"{label}.stderr.log").write_text(err, encoding="utf-8")
    return ToolResult(status, code, time.monotonic() - start, out, err)


def ys_quote(value):
    value = str(value)
    if any(c in value for c in ['"', "\n", "\r", ";", "\\"]):
        raise ValueError("Unsupported Yosys path; use Linux paths without quotes/semicolons")
    return '"' + value + '"'
