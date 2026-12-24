"""Execute the actual composite bootstrap, then measure an owned 500-table workload."""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
import time
from pathlib import Path

import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    metadata = yaml.safe_load((source / "action/action.yml").read_text())
    bootstrap = metadata["runs"]["steps"][1]["run"]
    with tempfile.TemporaryDirectory(prefix="schemasentry-m5-bootstrap-") as temporary:
        root = Path(temporary)
        output = root / "runtime-output"
        env = dict(
            os.environ,
            RUNNER_TEMP=str(root),
            GITHUB_OUTPUT=str(output),
            SS_ACTION_PATH=str(source / "action"),
        )
        started = time.perf_counter()
        subprocess.run(
            ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", bootstrap],
            env=env,
            check=True,
            timeout=60,
        )
        elapsed = time.perf_counter() - started
        runtime = dict(line.split("=", 1) for line in output.read_text().splitlines())["python"]
        assert Path(runtime).is_relative_to(root)
        # Equivalent trusted source import to action/run.py; no caller project is imported.
        env["PYTHONPATH"] = str(source / "src")
        subprocess.run(
            [
                runtime,
                str(source / "scripts/profile_m5.py"),
                "--database",
                args.database,
                "--setup-seconds",
                str(elapsed),
            ],
            env=env,
            check=True,
            timeout=240,
        )


if __name__ == "__main__":
    main()
