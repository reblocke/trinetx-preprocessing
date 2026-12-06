"""Exercise accepted source to separate mortality artifact, receipt and readback."""

import runpy
from pathlib import Path


def test_mortality_v2_end_to_end(tmp_path):
    runner = Path(__file__).resolve().parents[1] / "scripts/verify_mortality_v2_e2e.py"
    result = runpy.run_path(str(runner))["run"](tmp_path)
    assert result["legacy_unchanged"]
    assert result["encounters"]["FULL_DATA"] > result["encounters"]["AFTER_EXCLUSION"]
