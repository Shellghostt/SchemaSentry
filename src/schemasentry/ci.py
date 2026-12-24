"""GitHub Action orchestration. Inputs and errors are never echoed."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

from schemasentry.assessment import LEVELS, Report, assess, report_exit
from schemasentry.ci_summary import public_summary, secret_values
from schemasentry.diff import load_snapshot
from schemasentry.errors import ToolError
from schemasentry.evidence import Severity
from schemasentry.github import GitHub
from schemasentry.hints import load_hints
from schemasentry.introspect import capture_snapshot
from schemasentry.m4_migration import load_assessment_migration
from schemasentry.migration_directory import load_migration_directory, workspace_path
from schemasentry.report import report_json, report_markdown


class UsageError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    baseline: str
    after: str
    database: str
    migration: str
    directory: str
    hints: str
    default_schema: str
    threshold: Severity
    comment: str
    token: str

    @classmethod
    def read(cls, env: Mapping[str, str]) -> Settings:
        def value(name: str, default: str = "") -> str:
            result = env.get("INPUT_" + name, default)
            if len(result.encode()) > 64 * 1024 or "\x00" in result:
                raise UsageError
            return result

        settings = cls(
            value("BASELINE", "db/schema/snapshot.json"),
            value("AFTER"),
            value("DATABASE_URL"),
            value("MIGRATION"),
            value("MIGRATIONS_DIR"),
            value("HINTS"),
            value("DEFAULT_SCHEMA", "public"),
            cast(Severity, value("FAIL_ON", "high")),
            value("COMMENT", "auto"),
            value("TOKEN"),
        )
        path = PurePosixPath(settings.baseline)
        if (
            settings.threshold not in LEVELS
            or settings.comment not in ("auto", "true", "false")
            or bool(settings.after) == bool(settings.database)
            or (settings.migration and settings.directory)
            or not settings.default_schema
            or len(settings.default_schema) > 63
            or not settings.token
            or len(settings.token) > 8192
            or not settings.baseline
            or len(settings.baseline) > 1024
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != settings.baseline
            or "\\" in settings.baseline
            or any(ord(c) < 32 for c in settings.baseline)
        ):
            raise UsageError
        return settings


@dataclass(frozen=True)
class Context:
    repository: str
    number: int | None
    fork: bool
    comment: bool

    @classmethod
    def read(cls, env: Mapping[str, str], settings: Settings) -> Context:
        event = env.get("GITHUB_EVENT_NAME")
        if event not in ("pull_request", "push", "workflow_dispatch"):
            raise UsageError
        if (
            env.get("GITHUB_SERVER_URL", "https://github.com") != "https://github.com"
            or env.get("GITHUB_API_URL", "https://api.github.com") != "https://api.github.com"
        ):
            raise UsageError
        repository = env.get("GITHUB_REPOSITORY", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise UsageError
        with Path(env["GITHUB_EVENT_PATH"]).open("rb") as handle:
            data = handle.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise UsageError
        document = json.loads(data)
        if (
            not isinstance(document, dict)
            or document.get("repository", {}).get("full_name") != repository
        ):
            raise UsageError
        number = None
        fork = False
        if event == "pull_request":
            pr = document.get("pull_request", {})
            number = document.get("number")
            if type(number) is not int or number <= 0:
                raise UsageError
            if pr.get("base", {}).get("repo", {}).get("full_name") != repository:
                raise UsageError
            head = pr.get("head", {}).get("repo", {}).get("full_name")
            fork = head != repository
        if (fork and settings.database) or (
            settings.comment == "true" and (fork or number is None)
        ):
            raise UsageError
        return cls(
            repository,
            number,
            fork,
            settings.comment != "false" and number is not None and not fork,
        )


def private_write(path: Path, text: str) -> None:
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as handle:
        handle.write(text)


def env_outputs(env: Mapping[str, str], values: Mapping[str, str]) -> None:
    if any("\n" in value or "\r" in value for value in values.values()):
        raise ToolError("invalid Action output")
    with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(f"{key}={value}\n" for key, value in values.items()))


def run(env: Mapping[str, str], *, client: GitHub | None = None) -> int:
    context = None
    settings = None
    report: Report | None = None
    sha = ""
    paths: dict[str, str] = {}
    assessment_exit = 3
    step_exit = 3
    deadline = time.monotonic() + 55
    secrets: tuple[str, ...] = ()
    try:
        settings = Settings.read(env)
        context = Context.read(env, settings)
        secrets = secret_values(settings.database, settings.token)
        workspace = Path(env["GITHUB_WORKSPACE"])
        temp = Path(env["RUNNER_TEMP"])
        if (
            not workspace.is_absolute()
            or not temp.is_absolute()
            or any(c in str(temp) for c in "\r\n")
        ):
            raise UsageError
        client = client or GitHub(context.repository, settings.token, deadline=deadline)
        root = Path(tempfile.mkdtemp(prefix="schemasentry-", dir=temp))
        root.chmod(0o700)
        raw, sha = client.baseline(settings.baseline)
        baseline = root / "baseline.json"
        with baseline.open("xb") as handle:
            os.chmod(baseline, 0o600)
            handle.write(raw)
        before = load_snapshot(baseline)
        if settings.after:
            after = load_snapshot(workspace_path(workspace, settings.after))
        else:
            after = capture_snapshot(
                settings.database, schemas=before.schemas, analysis_evidence=True
            )
        migration = None
        if settings.migration:
            migration = load_assessment_migration(workspace_path(workspace, settings.migration))
        elif settings.directory:
            migration = load_migration_directory(
                workspace_path(workspace, settings.directory, directory=True)
            ).migration
        hints = load_hints(workspace_path(workspace, settings.hints)) if settings.hints else None
        report = assess(
            before,
            after,
            migration=migration,
            hints=hints,
            default_schema=settings.default_schema,
            threshold=settings.threshold,
        )
        assessment_exit = report_exit(report)
        paths = {
            "report-json": str(root / "report.json"),
            "report-markdown": str(root / "report.md"),
        }
        private_write(Path(paths["report-json"]), report_json(report))
        private_write(Path(paths["report-markdown"]), report_markdown(report))
        if time.monotonic() > deadline:
            raise ToolError("Action analysis deadline exceeded")
        summary = public_summary(report, sha, secrets)
        with Path(env["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(summary)
        if context.comment:
            assert context.number is not None
            client.comment(context.number, summary)
        step_exit = assessment_exit
        env_outputs(
            env,
            {
                **paths,
                "baseline-sha": sha,
                "assessment-exit-code": str(assessment_exit),
                "exit-code": str(step_exit),
                "analysis-status": report.analysis_status,
                "overall-risk": report.overall_risk or "none",
            },
        )
    except Exception as exc:
        step_exit = 4 if isinstance(exc, UsageError) else 3
        failure = public_summary(None, sha, secrets)
        if context is not None and settings is not None:
            try:
                with Path(env["GITHUB_STEP_SUMMARY"]).open(
                    "a", encoding="utf-8", newline="\n"
                ) as handle:
                    handle.write(failure)
                if context.comment and client is not None:
                    assert context.number is not None
                    client.comment(context.number, failure)
            except Exception:
                pass
        with suppress(Exception):
            env_outputs(
                env,
                {
                    "assessment-exit-code": str(assessment_exit),
                    "exit-code": str(step_exit),
                    "analysis-status": "error",
                    "overall-risk": "unknown",
                },
            )
        # Never print exception text, API bodies, paths, SQL or connection parameters.
        print("SchemaSentry Action could not complete analysis/publication.", file=sys.stderr)
    print(f"SchemaSentry Action: assessment exit {assessment_exit}; step exit {step_exit}.")
    return step_exit


if __name__ == "__main__":
    raise SystemExit(run(os.environ))
