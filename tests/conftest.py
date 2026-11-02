from pathlib import Path
import shutil
import pytest
from rtl_opt.config import load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(params=["comb", "seq"])
def eda_case(request, tmp_path):
    if not all(shutil.which(t) for t in ("yosys", "iverilog", "vvp")):
        pytest.skip("EDA tools not available")
    if not (ROOT / "third_party/nangate45/NangateOpenCellLibrary_typical.lib").exists():
        pytest.skip("Run scripts/fetch_library.py first")
    cfg = load_config(ROOT / f"configs/smoke_{request.param}.json")
    cfg.output_dir = str(tmp_path / "runs")
    return cfg, request.param
