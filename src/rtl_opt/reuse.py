"""Import a previous winner as untrusted RTL, never as cached validation."""
import json
import re
from pathlib import Path

from .models import PipelineError
from .storage import file_hash


def prior_candidate(directory, cfg):
    root = Path(directory)
    try:
        summary, previous, manifest = [
            json.loads((root / name).read_text(encoding="utf8"))
            for name in ("summary.json", "config.json", "manifest.json")]
        if (summary["status"] != "IMPROVED" or summary["final_evidence"]["status"] != "PASS"
                or summary["run_id"] != manifest["run_id"] or previous["top"] != cfg.top):
            raise ValueError("Expected a validated improvement of the same top")
        hashes = [manifest["inputs"][p] for p in previous["sources"]]
        if hashes != [file_hash(p) for p in cfg.sources]:
            raise ValueError("Original RTL differs")
        ident = summary["best_id"]
        if not re.fullmatch(r"c\d+", ident):
            raise ValueError("Invalid candidate identifier")
        record = next(c for c in summary["candidates"] if c["id"] == ident)
        repairs = record["repairs"]
        if type(repairs) is not int or repairs < 0:
            raise ValueError("Invalid repair number")
        candidate = root / "candidates" / ident / f"r{repairs}" / "candidate.v"
        final = root / "final/optimized.v"
        if candidate.read_bytes() != final.read_bytes():
            raise ValueError("Prior winner differs from its candidate")
        return final.read_text(encoding="utf8"), {
            "run_id": summary["run_id"], "candidate": ident, "sha256": file_hash(final)}
    except (ValueError, KeyError, TypeError, StopIteration, OSError) as exc:
        raise PipelineError("REUSE_ERROR", f"Cannot reuse prior RTL: {exc}") from exc
