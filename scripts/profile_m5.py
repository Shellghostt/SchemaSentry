"""Owned 500-table Action workload: live read-only capture and real local REST I/O."""

from __future__ import annotations

import argparse
import gc
import json
import shutil
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

from m5_fixture_api import TOKEN, Oracle, api
from profile_m3 import memory
from profile_m4 import large_case
from psycopg.conninfo import make_conninfo

from schemasentry.ci import run
from schemasentry.snapshot import to_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, help="Owned disposable administrator DSN")
    parser.add_argument("--cycles", type=int, default=4)
    parser.add_argument("--setup-seconds", type=float, default=0)
    args = parser.parse_args()
    if not 1 <= args.cycles <= 12:
        parser.error("cycles must be in 1..12")
    with tempfile.TemporaryDirectory(prefix="schemasentry-m5-profile-") as temporary:
        root = Path(temporary)
        with large_case(args.database, root) as (case, preparation):
            before, _, source, _ = case
            workspace = root / "workspace"
            workspace.mkdir()
            migrations = workspace / "migrations"
            migrations.mkdir()
            statements = source.splitlines()
            for n in range(0, len(statements), 24):
                (migrations / f"{n:04d}.sql").write_text(
                    "\n".join(statements[n : n + 24]), encoding="utf-8"
                )
            runner = root / "runner"
            runner.mkdir()
            event = root / "event.json"
            event.write_text(
                json.dumps(
                    {
                        "repository": {"full_name": "owner/repo"},
                        "number": 7,
                        "pull_request": {
                            "base": {"repo": {"full_name": "owner/repo"}},
                            "head": {"repo": {"full_name": "owner/repo"}},
                        },
                    }
                )
            )
            env = {
                "INPUT_DATABASE_URL": make_conninfo(args.database, dbname=before.database),
                "INPUT_TOKEN": TOKEN,
                "INPUT_MIGRATIONS_DIR": "migrations",
                "GITHUB_REPOSITORY": "owner/repo",
                "GITHUB_EVENT_NAME": "pull_request",
                "GITHUB_EVENT_PATH": str(event),
                "GITHUB_WORKSPACE": str(workspace),
                "RUNNER_TEMP": str(runner),
                "GITHUB_OUTPUT": str(root / "outputs"),
                "GITHUB_STEP_SUMMARY": str(root / "summary"),
            }
            oracle = Oracle()
            oracle.baseline = to_json(before).encode()
            durations = []
            with api(oracle) as client:
                started = time.perf_counter()
                assert run(env, client=client) == 2
                first = time.perf_counter() - started
                assert first + args.setup_seconds < 60, "unchanged complete Action budget"
                gc.collect()
                initial_memory = memory()
                initial_threads = threading.active_count()
                tracemalloc.start()
                initial = tracemalloc.take_snapshot()
                for cycle in range(args.cycles):
                    # Each invocation gets a new API deadline, as a real Action step does.
                    client.deadline = time.monotonic() + 55
                    started = time.perf_counter()
                    assert run(env, client=client) == 2
                    durations.append(time.perf_counter() - started)
                    assert durations[-1] < 60
                    values = dict(
                        line.split("=", 1) for line in (root / "outputs").read_text().splitlines()
                    )
                    report = json.loads(Path(values["report-json"]).read_text(encoding="utf-8"))
                    assert report["analysisStatus"] == "complete" and len(report["findings"]) == 81
                    for output in runner.iterdir():
                        shutil.rmtree(output)
                    # Oracle request capture is test bookkeeping, not an application leak.
                    oracle.requests.clear()
                    gc.collect()
                    print(
                        json.dumps({"cycle": cycle + 1, "seconds": durations[-1], **memory()}),
                        flush=True,
                    )
                retained = sum(
                    item.size_diff
                    for item in tracemalloc.take_snapshot().compare_to(initial, "lineno")
                )
                current = memory()
                assert retained < 8 * 1024 * 1024
                assert current["peakRssBytes"] is not None and current["peakRssBytes"] < 300_000_000
                assert threading.active_count() <= initial_threads + 1
                assert len(oracle.comments) == 1
                print(
                    json.dumps(
                        {
                            "python": sys.version.split()[0],
                            "tables": 500,
                            "findings": 81,
                            "setupSeconds": args.setup_seconds,
                            "firstActionSeconds": first,
                            "setupPlusActionSeconds": first + args.setup_seconds,
                            "cycles": args.cycles,
                            "retainedTracedBytes": retained,
                            "memoryBefore": initial_memory,
                            "memoryAfter": current,
                            "comments": len(oracle.comments),
                            "preparation": preparation,
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    main()
