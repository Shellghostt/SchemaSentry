# M5 Action validation

Date: 2026-12-25. Branch: `feat/m5-implementation`, published to origin. Baseline: M4 merged
through PR #4 at `e96294e7735f1dac0e5094611781a9c985b4e9f5`. Accepted
[ADR 0006](../adr/0006-m5-action-boundary.md) was committed at `570b71f` before code.
M5 implements SS-026–SS-028 and preserves the ten rules and 68 reviewed rule cases.
No migration prediction, new dialect, duration estimator, release or merge is included.

## Gates and reproducibility

Baseline `make test lint type build check-docs` passed before implementation on Windows,
Python 3.12.10: 321 passed, 92 database-dependent skips in 72.08 s. This was an offline
baseline, not a claimed live database run. M5 live gates use one new owned PostgreSQL 16.16
container, bound to localhost, with ephemeral tmpfs data. Test fixtures create/drop their
own schemas; the profiler creates and drops only its exact randomly named database.
Existing project containers and volumes were not changed or pruned.

```powershell
# Point this variable only at an owned disposable test server.
$env:SCHEMASENTRY_TEST_DATABASE_URL='<owned-test-DSN>'
make test lint type build check-docs
make audit
```

The first complete M5 native run passed 427 tests with 8 intentional skips in 91.48 s,
plus Ruff, strict typing of 42 source files, a wheel build and 13 generated document/schema
checks. The final rerun below includes the later host-guard and entrypoint tests.
`make audit` reports **No known vulnerabilities found** for the unchanged hashed runtime lock.
The existing setuptools license-table deprecation warning remains; package build succeeds.

`docker build -t schemasentry:m5-local .` passes. An installed-runtime smoke under Python
3.12.16 imports `/usr/local/lib/python3.12/site-packages/schemasentry`, exercises all 59 M3
oracles (including two expected hint errors), nine M4 CLI cases, 30 structural CLI fixtures
and two offline metadata commands. It does not import the mounted source package.

## Boundary evidence

- `test_m5_action.py` uses the real urllib request boundary against an owned threaded HTTP
  server: default-branch resolution, pinned SHA/raw baseline, bot-owned create/update, pagination,
  user-marker spoofing, duplicate refusal, denied writes, redirect refusal and response bounds.
- All nine reviewed M4 verdicts and every fail-on threshold pass through the Action runner.
  Incomplete analysis preserves exit 3; critical reports preserve exit 2. Publication failure
  preserves the separate assessment exit and fails the step with 3.
- Forks receive offline-only analysis and no comment writes. Privileged/unsupported events,
  alternate API hosts and invalid inputs are rejected before API contact.
- Configured token/DSN components and encoded forms are redacted in the public projection.
  Raw SQL/defaults/free-form evidence and API/DB exception bodies are omitted. Tests include
  malicious Markdown, mentions, secret-bearing objects and failure paths. Raw reports remain
  private and can contain application/schema secrets; there is no universal secret detector.
- Output failure replaces a prior report with a fixed failure summary when the verified
  publication context permits it. Actual GitHub writes are not made by local tests.
- `test_m5_directory.py` proves single-file/directory CLI parity with LF-controlled evidence,
  cross-file transaction wrappers, incomplete unsupported SQL, aggregate bounds, output/input
  collision refusal, workspace scope and links. SQL is parsed, never applied.
- `test_m5_metadata.py` checks immutable setup pinning, input-as-env shell wiring and executes
  the actual `python -I action/run.py` entrypoint from a poisoned caller import directory.
  The caller package is not imported or executed.

The initial test authoring failures were a fixture-root path and Windows CRLF parity setup;
both were corrected in the tests. Ruff formatting/import findings were fixed without exclusions.
No rule oracle, budget, exit policy or security guard was relaxed.

## 500-table Action and resources

The workload runs as the image's non-root app user in Linux, with 3 CPU/1,500 MiB container
limits and read-only source/fixture mounts. It creates 500 populated tables (100 rows each),
enum references and incoming outside-schema FKs. Only generated fixture DDL is executed by the
test harness; the product Action performs read-only capture. The observed before/after states
produce **81 findings**, complete analysis and the expected blocking exit 2.

`scripts/check_action_runtime.py` extracts and executes the **actual bootstrap shell block**
from `action/action.yml`, creating a fresh venv and installing hashed runtime dependencies.
It then runs `scripts/profile_m5.py` through that interpreter and the trusted Action source.
The profiler exercises real read-only PostgreSQL capture, bounded directory parsing, assessment,
both private reports, job summary/env files and real HTTP create/update against the local REST
oracle. It asserts the unchanged **60 s** setup-plus-first-analysis budget and **300 MB** peak RSS.

Initial executed result on Python 3.12.16 / PostgreSQL 16.16:

| Measurement | Result |
|---|---:|
| Fresh actual Action venv/dependency bootstrap | 11.308 s |
| First complete 500-table Action invocation | 0.783 s |
| Bootstrap + first invocation | **12.091 s**, below 60 s |
| Four traced repeated invocations | 2.672–3.554 s each |
| Peak process RSS | **126,640,128 bytes**, below 300 MB |
| Retained traced allocations after GC | 371,341 bytes, below the 8 MiB lifecycle guard |
| Published local-oracle comments after repeat runs | **1**, updated in place |

Fixture creation, Docker image pull/build and provision of Python itself are excluded from this
Action-runtime timer. GitHub.com WAN latency and hosted setup-python execution are not reproduced
by a local REST oracle. Finite synthetic resource measurements do not prove universal leak freedom.
Final source rerun measurements are recorded below rather than replacing the initial observation.

## Publication status and limits

The new CI job exercises the actual composite with a default-branch fixture via real GitHub
read-only API access, followed by the bootstrap/500-table budget workload. Existing Python
3.12/3.13, PostgreSQL 13/15/16 and dependency-audit jobs remain. This workflow has now passed all seven jobs; see the publication follow-up below. Real
GitHub PR comment writes remain untested; local-oracle proof is separate from hosted execution.

Raw logs remain under ignored workspace `.codex-temp/schemasentry-m5-*`: `baseline.log`,
`final-native.log`, `audit.log`, `runtime-build.log`, `installed.log` and `action-profile.log`.
Read [Action usage](../../action/README.md) for baseline privacy, credentials, permission scopes,
concurrency, supported events, limits and raw-report handling. No actual developer database,
repository baseline or external PR comment was modified.

## Final source rerun

At runtime source `7766272`, native canonical gates pass: **430 passed, 8 skipped in 80.02 s**,
Ruff check/format, strict typing of 42 source files, wheel build and 13 generated-doc/schema checks.
The eight skips are the existing reviewed offline-only M3 live cases: 0014 untested version,
0015 contradictory typmods, 0021 legacy CHECK omission, 0027 invalid index, 0031 legacy keys,
0032 custom opclass, 0052 unproven assignment cast and 0055 SQL/snapshot mismatch. Their offline
oracles pass. No new M5 test was skipped.

The final non-root installed-image smoke passes with the same 59/9/30 oracle/CLI counts. Repeating
the actual bootstrap and 500-table workload gives **10.499 s setup + 0.637 s first invocation =
11.136 s**, with four traced repetitions at **2.041–2.403 s**. Peak RSS is **126,402,560 bytes**;
retained traced allocation is **370,951 bytes**, with one updated local-oracle comment. Thread
lifecycle guards pass. These use the same unchanged 60 s/300 MB/8 MiB resource guards.

A separate real GitHub.com **read-only** Action-runner check retrieves the committed M4 fixture
from `Shellghostt/SchemaSentry` default branch at `e96294e7735f1dac0e5094611781a9c985b4e9f5`,
compares it offline, and returns complete/exit 0. It uses existing GitHub authentication without
printing credentials and makes **zero comment writes**. This verifies the REST version, raw media
type and pinned-provider behavior, not GitHub-hosted execution or hosted performance.

## Publication follow-up

The user authorized the push. [CI 51667709608](https://github.com/Shellghostt/SchemaSentry/actions/runs/51667709608) at `d931705` passed all seven jobs:
Python 3.12/3.13, PostgreSQL 13/15/16, dependency audit and the actual Action/500-table job.
The first publication exposed a helper-import difference between `python -m pytest` and
the `pytest` console entrypoint. An explicit test-only scripts path fixes both; targeted
console tests and local lint/type/docs passed before pushing. No runtime policy or gate changed.

The hosted runner's actual composite smoke uses GitHub.com read-only baseline retrieval.
The complete 500-table bootstrap/profile job measured **5.325 s setup + 0.520 s first invocation
= 5.846 s**, peak RSS **130,949,120 bytes**, retained traced allocation **370,333 bytes**,
81 findings and one local-oracle comment after four cycles. The hosted profiler's comment
HTTP endpoint remains a local oracle; no external PR comment writes or hosted WAN comment
latency are claimed. Python jobs passed **346 tests, 92 expected no-database skips** each;
the separate PostgreSQL matrix ran the live integration gates. No PR/merge/release was created.
