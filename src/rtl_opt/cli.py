import argparse
import json
import sys
import uuid
from pathlib import Path
from .config import load_config
from .models import PipelineError
from .storage import write_json


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rtl-opt")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "baseline", "optimize", "replay", "structural"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True)
        if name in ("optimize", "replay"):
            p.add_argument("--from-run", type=Path, required=name == "replay",
                           help="First revalidate the winning RTL of this run directory")
    batch = sub.add_parser("batch")
    batch.add_argument("--configs", nargs="+", required=True)
    batch.add_argument("--output", default="runs/batch-summary.json")
    args = parser.parse_args(argv)
    try:
        from .graph import RunContext, doctor
        if args.command == "batch":
            results = []
            for path in args.configs:
                try:
                    cfg = load_config(path)
                    results.append(RunContext(cfg).run())
                except (PipelineError, OSError, ValueError) as exc:
                    results.append({"config": path, "status": getattr(exc, "status", "CONFIG_ERROR"),
                                    "error": str(exc)})
            write_json(args.output, results)
            print(json.dumps({"summary": str(Path(args.output).resolve()), "cases": len(results)}, indent=2))
            return 0 if all(r["status"] in ("IMPROVED", "NO_IMPROVEMENT") for r in results) else 1
        cfg = load_config(args.config)
        if args.command == "doctor":
            workdir = Path(cfg.output_dir) / ("doctor-" + uuid.uuid4().hex[:8])
            checks = doctor(cfg, workdir)
            write_json(workdir / "doctor.json", checks)
            print(json.dumps(checks, indent=2))
            return 0 if all(c["status"] == "OK" for name, c in checks.items()
                            if name != "model") else 1
        summary = RunContext(cfg, args.command, from_run=getattr(args, "from_run", None)).run()
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if summary["status"] in ("BASELINE_OK", "IMPROVED", "NO_IMPROVEMENT") else 1
    except (PipelineError, OSError, ValueError, ImportError) as exc:
        print(json.dumps({"status": getattr(exc, "status", "ERROR"), "error": str(exc)}),
              file=sys.stderr)
        return 2
