import hashlib
import json
import os
from dataclasses import asdict, is_dataclass
from pathlib import Path


def json_default(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False,
                              default=json_default), encoding="utf-8")
    os.replace(tmp, path)


def append_json(path, data):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, default=json_default) + "\n")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                    default=json_default).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def input_manifest(cfg):
    paths = set(cfg.sources + [cfg.liberty])
    if cfg.testbench:
        paths.add(cfg.testbench)
    if cfg.protocol_testbench:
        paths.add(cfg.protocol_testbench)
    for directory in cfg.include_dirs:
        paths.update(str(p) for p in Path(directory).rglob("*") if p.is_file())
    return {p: file_hash(p) for p in sorted(paths)}
