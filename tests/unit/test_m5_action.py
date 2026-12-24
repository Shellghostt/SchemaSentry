"""Exercise actual HTTP serialization against an owned local GitHub API oracle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from schemasentry import ci
from schemasentry.ci_summary import public_summary, secret_values
from schemasentry.diff import load_snapshot
from schemasentry.errors import ToolError
from schemasentry.github import MARKER
from scripts.m5_fixture_api import SHA, TOKEN, Oracle, api, bot

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "corpus-m4/0064-index-concurrent-build"


def environment(tmp_path: Path, *, fork: bool = False) -> dict[str, str]:
    workspace = tmp_path / "workspace"
    temp = tmp_path / "runner"
    workspace.mkdir()
    temp.mkdir()
    (workspace / "after.json").write_bytes((CASE / "before.json").read_bytes())
    # A PR's poisoned local baseline must not replace the default-branch API snapshot.
    (workspace / "baseline.json").write_text("not a snapshot")
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {
                "repository": {"full_name": "owner/repo"},
                "number": 7,
                "pull_request": {
                    "base": {"repo": {"full_name": "owner/repo"}},
                    "head": {"repo": {"full_name": "fork/repo" if fork else "owner/repo"}},
                },
            }
        )
    )
    return {
        "INPUT_AFTER": "after.json",
        "INPUT_TOKEN": TOKEN,
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_EVENT_PATH": str(event),
        "GITHUB_WORKSPACE": str(workspace),
        "RUNNER_TEMP": str(temp),
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }


def outputs(env: dict[str, str]) -> dict[str, str]:
    return dict(line.split("=", 1) for line in Path(env["GITHUB_OUTPUT"]).read_text().splitlines())


def test_action_pins_baseline_creates_then_updates_one_comment(tmp_path: Path) -> None:
    env = environment(tmp_path)
    oracle = Oracle()
    with api(oracle) as client:
        assert ci.run(env, client=client) == 0
        assert ci.run(env, client=client) == 0
    methods = [method for method, _, _ in oracle.requests]
    assert methods.count("POST") == 1 and methods.count("PATCH") == 1
    assert len(oracle.comments) == 1
    assert "**complete**" in oracle.comments[0]["body"]
    result = outputs(env)
    assert result["baseline-sha"] == SHA and result["assessment-exit-code"] == "0"
    assert Path(result["report-json"]).is_relative_to(Path(env["RUNNER_TEMP"]))
    assert json.loads(Path(result["report-json"]).read_text())["analysisStatus"] == "complete"


def test_comment_pagination_ownership_and_duplicate_refusal() -> None:
    oracle = Oracle()
    oracle.comments = [
        {"id": n, "body": MARKER + "\nspoof", "user": {"type": "User"}} for n in range(100)
    ] + [bot(102)]
    with api(oracle) as client:
        client.comment(7, MARKER + "\nnew")
        assert oracle.comments[-1]["body"].endswith("new")
        oracle.comments.append(bot(103))
        with pytest.raises(ToolError, match="multiple"):
            client.comment(7, MARKER + "\nother")
    assert sum(method == "PATCH" for method, _, _ in oracle.requests) == 1
    assert not any(method == "POST" for method, _, _ in oracle.requests)


def test_forks_are_offline_without_comments(tmp_path: Path) -> None:
    env = environment(tmp_path, fork=True)
    oracle = Oracle()
    with api(oracle) as client:
        assert ci.run(env, client=client) == 0
        env["INPUT_DATABASE_URL"] = "postgresql://synthetic:secret@localhost/db"
        env["INPUT_AFTER"] = ""
        oracle.requests.clear()
        assert ci.run(env, client=client) == 4
        assert not oracle.requests
    assert not oracle.comments


@pytest.mark.parametrize(
    "updates",
    [
        {"INPUT_FAIL_ON": "$(execute)"},
        {"INPUT_MIGRATION": "x", "INPUT_MIGRATIONS_DIR": "x"},
        {"INPUT_BASELINE": "../evil"},
        {"GITHUB_EVENT_NAME": "pull_request_target"},
        {"INPUT_COMMENT": "invalid"},
        {"GITHUB_API_URL": "https://untrusted.invalid"},
        {"INPUT_AFTER": "", "INPUT_DATABASE_URL": ""},
    ],
)
def test_invalid_inputs_and_privileged_events_never_contact_api(
    tmp_path: Path,
    updates: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = environment(tmp_path)
    env.update(updates)
    oracle = Oracle()
    with api(oracle) as client:
        assert ci.run(env, client=client) == 4
    assert not oracle.requests
    assert TOKEN not in capsys.readouterr().out


def test_write_denial_and_bad_input_cannot_leave_a_clean_comment(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = environment(tmp_path)
    oracle = Oracle()
    oracle.deny = True
    with api(oracle) as client:
        assert ci.run(env, client=client) == 3
        assert outputs(env)["assessment-exit-code"] == "0"
        oracle.deny = False
        oracle.comments = [bot(101)]
        Path(env["GITHUB_WORKSPACE"], "after.json").write_text(TOKEN)
        assert ci.run(env, client=client) == 3
    assert "failed" in oracle.comments[0]["body"]
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err + Path(env["GITHUB_STEP_SUMMARY"]).read_text()


def test_redirects_and_response_bounds_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    oracle = Oracle()
    oracle.redirect = True
    with api(oracle) as client:
        with pytest.raises(ToolError):
            client.baseline("db/schema/snapshot.json")
        assert not any("credential-trap" in path for _, path, _ in oracle.requests)
        monkeypatch.setattr("schemasentry.github.MAX_SNAPSHOT_BYTES", 32)
        oracle.redirect = False
        with pytest.raises(ToolError, match="bound"):
            client.baseline("db/schema/snapshot.json")


def test_public_summary_omits_raw_evidence_and_redacts_secret_components() -> None:
    from schemasentry.assessment import assess

    snapshot = load_snapshot(CASE / "before.json")
    report = assess(snapshot, snapshot)
    dsn = "postgresql://private_user:private%21password@private_host/private_db"
    secrets = secret_values(dsn, TOKEN)
    assert "private!password" in secrets and "private%21password" in secrets
    from schemasentry.evidence import Evidence

    from_case = load_snapshot(ROOT / "corpus-m4/0063-index-ordinary-build/after.json")
    report = assess(snapshot, from_case)
    assert report.findings
    finding = report.findings[0].model_copy(
        update={
            "object": TOKEN + " @everyone <script> " + dsn,
            "evidence": (Evidence(source="migration", detail="UNCONFIGURED_SQL_SECRET"),),
        }
    )
    report = report.model_copy(update={"findings": (finding,)})
    text = public_summary(report, SHA, secrets)
    for value in (*secrets, "UNCONFIGURED_SQL_SECRET", "@everyone", "<script>"):
        assert value not in text
    assert "[redacted]" not in text  # Markdown brackets are escaped.


def test_output_failure_fails_the_check(tmp_path: Path) -> None:
    env = environment(tmp_path)
    env["GITHUB_OUTPUT"] = env["RUNNER_TEMP"]  # A directory cannot be a command file.
    oracle = Oracle()
    with api(oracle) as client:
        assert ci.run(env, client=client) == 3
    assert len(oracle.comments) == 1 and "failed" in oracle.comments[0]["body"]


@pytest.mark.parametrize(
    "threshold, expected", [("low", 1), ("medium", 1), ("high", 1), ("critical", 0)]
)
def test_fail_on_preserves_the_assessment_policy(
    tmp_path: Path, threshold: str, expected: int
) -> None:
    env = environment(tmp_path)
    folder = ROOT / "corpus-m4/0063-index-ordinary-build"
    workspace = Path(env["GITHUB_WORKSPACE"])
    (workspace / "after.json").write_bytes((folder / "after.json").read_bytes())
    (workspace / "migration.sql").write_bytes((folder / "migration.sql").read_bytes())
    env.update(INPUT_FAIL_ON=threshold, INPUT_MIGRATION="migration.sql")
    oracle = Oracle()
    oracle.baseline = (folder / "before.json").read_bytes()
    with api(oracle) as client:
        assert ci.run(env, client=client) == expected
    assert outputs(env)["assessment-exit-code"] == str(expected)


def test_incomplete_overrides_risk_and_live_errors_stay_private(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = environment(tmp_path)
    oracle = Oracle()
    payload = json.loads(oracle.baseline)
    payload.pop("catalogEvidence")
    oracle.baseline = json.dumps(payload).encode()
    with api(oracle) as client:
        assert ci.run(env, client=client) == 3
        assert outputs(env)["analysis-status"] == "incomplete"
        dsn = "postgresql://PRIVATE_USER:PRIVATE_PASSWORD@private-host/private_db"
        env.update(INPUT_AFTER="", INPUT_DATABASE_URL=dsn)

        def failed_capture(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError(dsn + TOKEN)

        monkeypatch.setattr(ci, "capture_snapshot", failed_capture)
        assert ci.run(env, client=client) == 3
    captured = capsys.readouterr()
    text = captured.out + captured.err + Path(env["GITHUB_STEP_SUMMARY"]).read_text()
    assert "PRIVATE_PASSWORD" not in text and TOKEN not in text and dsn not in text


def test_action_preserves_all_nine_reviewed_m4_verdicts(tmp_path: Path) -> None:
    env = environment(tmp_path)
    workspace = Path(env["GITHUB_WORKSPACE"])
    env["INPUT_MIGRATION"] = "migration.sql"
    oracle = Oracle()
    with api(oracle) as client:
        for folder in sorted((ROOT / "corpus-m4").iterdir()):
            expected = json.loads((folder / "expected.json").read_text())
            oracle.baseline = (folder / "before.json").read_bytes()
            (workspace / "after.json").write_bytes((folder / "after.json").read_bytes())
            (workspace / "migration.sql").write_bytes((folder / "migration.sql").read_bytes())
            assert ci.run(env, client=client) == expected["exitHigh"], folder.name
            assert outputs(env)["analysis-status"] == expected["analysisStatus"]
    assert len(oracle.comments) == 1
