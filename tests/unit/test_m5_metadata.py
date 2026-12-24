from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_composite_passes_inputs_as_data_and_pins_setup() -> None:
    metadata = yaml.safe_load((ROOT / "action/action.yml").read_text())
    assert metadata["runs"]["using"] == "composite"
    setup, runtime, assessment = metadata["runs"]["steps"]
    assert re.fullmatch(r"actions/setup-python@[0-9a-f]{40}", setup["uses"])
    assert "--require-hashes" in runtime["run"] and "--isolated" in runtime["run"]
    assert "../requirements.lock" in runtime["run"]
    assert "${{ inputs." not in runtime["run"] + assessment["run"]
    assert assessment["run"] == '"$SS_PYTHON" -I "$SS_ACTION_PATH/run.py"'
    assert assessment["env"]["INPUT_DATABASE_URL"] == "${{ inputs.database-url }}"
    assert metadata["outputs"]["exit-code"]["value"] == "${{ steps.assessment.outputs.exit-code }}"


def test_actual_entrypoint_ignores_caller_import_poison(tmp_path: Path) -> None:
    poisoned = tmp_path / "schemasentry"
    poisoned.mkdir()
    (poisoned / "__init__.py").write_text("raise RuntimeError('CALLER_CODE_EXECUTED')")
    env = dict(os.environ, PYTHONPATH=str(tmp_path), INPUT_AFTER="", INPUT_DATABASE_URL="")
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "action/run.py")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 4
    assert b"CALLER_CODE_EXECUTED" not in result.stdout + result.stderr
    assert b"Traceback" not in result.stderr
