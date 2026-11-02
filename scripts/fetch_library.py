"""Fetch a pinned Nangate45 typical Liberty file; never execute downloaded code."""
import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

COMMIT = "202c7fccbce32e86db899c54b0a0f0484f869cc3"
URL = ("https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/"
       + COMMIT + "/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib")
SHA256 = "8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", default="third_party/nangate45")
    args = parser.parse_args()
    directory = Path(args.directory)
    directory.mkdir(parents=True, exist_ok=True)
    data = urllib.request.urlopen(URL, timeout=60).read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != SHA256:
        raise RuntimeError("Downloaded Liberty hash differs from the pinned file")
    path = directory / "NangateOpenCellLibrary_typical.lib"
    path.write_bytes(data)
    (directory / "provenance.json").write_text(json.dumps(
        {"source": URL, "commit": COMMIT, "sha256": actual, "bytes": len(data)}, indent=2))
    print(path.resolve())


if __name__ == "__main__":
    main()
