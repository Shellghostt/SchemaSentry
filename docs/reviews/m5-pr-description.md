# M5: add a guarded GitHub Action and ordered migration evidence

## What this changes

SS-026–SS-028 add a composite Action that compares observed PostgreSQL states against a
snapshot pinned from the repository's default branch. It supports offline after snapshots,
read-only live capture, configurable fail-on, private raw reports and one bot-owned PR comment
updated in place. `compare --migrations-dir` adds bounded ordered secondary SQL evidence.
The ten reviewed rules, 68 corpus cases, schemas and existing exit policies remain compatible.

## Why

[ADR 0006](../adr/0006-m5-action-boundary.md) defines the Action trust boundary: trusted pinned
source and hashed dependencies, no caller-script execution, fork/event restrictions, bounded
fixed-host REST requests, explicit output failures and an allowlisted public summary. Neither
the CLI nor the Action executes migrations or predicts an after state.

## How it was verified

```text
make test lint type build check-docs
make audit
docker build -t schemasentry:m5-local .
```

Native Python 3.12.10 against owned PostgreSQL 16.16 passes 430 tests with 8 intentional skips,
Ruff, strict source typing, wheel build and generated-document/schema checks. The runtime
dependency audit reports no known vulnerabilities. Installed Python 3.12.16 runtime checks
pass all 59 M3 oracles, nine M4 CLI cases, 30 structural fixtures and offline metadata commands.

The actual Action bootstrap plus a complete 500-table workload takes 11.136 s under the
unchanged 60 s budget; peak RSS is 126,402,560 bytes under 300 MB. The workload includes live
read-only capture, ordered evidence, 81 findings, both private reports and HTTP create/update
against a local API oracle. Four repeated runs keep one comment, with 370,951 retained traced
bytes after GC. [Validation](../testing/m5-action.md) records commands and timing scope.

Tests cover default-branch pinning, pagination, bot ownership, duplicate refusal, denied writes,
redirects, bounds, caller import poisoning, fork/event/host restrictions, configured-secret
redaction and output failures. A real GitHub.com read-only default-branch retrieval also passes; zero external PR comments were posted. Hosted GitHub Action and
Python/PostgreSQL CI pass in [run 51667709608](https://github.com/Shellghostt/SchemaSentry/actions/runs/51667709608). Raw reports can contain
schema secrets; [usage](../../action/README.md) documents permissions, concurrency and limits.

## Checklist

- [x] Meaningful behavior and boundary tests added
- [x] Native lint/type/test/build/docs and dependency audit pass
- [x] Milestone, baseline convention, privacy and usage documentation updated
- [x] ADR accepted before dependent code
- [x] Local measurements distinguished from hosted CI and external write proof
- [x] No actual developer database, baseline or external comment modified
- [x] Published final seven-job CI passes before merge

Review draft for the published feature branch; no PR, merge or release has been created for M5.
