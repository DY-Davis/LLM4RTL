"""Replay one archived failure locally. Only its repair may invoke the model."""
import argparse
from pathlib import Path

from rtl_opt.config import load_config
from rtl_opt.graph import RunContext
from rtl_opt.storage import file_hash, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--failed", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    cfg = load_config(args.config)
    cfg.output_dir = str(args.out.resolve())
    cfg.budget.max_candidates = cfg.budget.max_calls = cfg.budget.max_repairs = 1
    cfg.llm.max_retries = 0
    ctx = RunContext(cfg)
    complete = ctx.client.complete
    replay = args.failed.read_text(encoding="utf-8")

    def replay_then_repair(prompt):
        if ctx.current.repairs == 0:
            return replay
        return complete(prompt)

    ctx.client.complete = replay_then_repair
    origin = {"initial": "OFFLINE_REPLAY", "path": str(args.failed.resolve()),
              "sha256": file_hash(args.failed), "repair_backend": cfg.llm.backend}
    write_json(ctx.root / "replay.json", origin)
    result = ctx.run()
    write_json(args.out / "summary.json", {"origin": origin, "run": result})
    print(result["status"], result["best_id"], result["budget"], flush=True)
    return 0 if result["status"] in ("IMPROVED", "NO_IMPROVEMENT") else 1


if __name__ == "__main__":
    raise SystemExit(main())
