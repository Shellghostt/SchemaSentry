# SchemaSentry GitHub Action

M5 provides a composite Action for Ubuntu, Python 3.12 and GitHub.com. It compares observed
PostgreSQL states under the existing ten-rule policy. It never applies migrations or predicts
their after state. There is no released `v1` Action tag: pin a reviewed full commit SHA.
The Action lives at `Shellghostt/SchemaSentry/action@FULL_COMMIT_SHA`.

## Baseline convention

Capture the current reviewed default-branch state with the same tool version and schema scope:

```sh
# SCHEMASENTRY_DATABASE_URL must be supplied through your secret mechanism.
mkdir -p db/schema
schemasentry snapshot --analysis-evidence --output db/schema/snapshot.json
```

Review and commit `db/schema/snapshot.json` on the repository's **default branch** before enabling
this gate. Snapshots can contain internal identifiers, defaults and other schema data; review them
before committing to a public repository. Fix capture timestamps when byte reproducibility matters.
Missing baselines fail the check; an empty baseline is never invented.

Every invocation resolves the default branch through GitHub REST, pins its current commit and reads
that exact baseline. A PR's replacement baseline cannot weaken its own check. `baseline` selects a
relative file path, not a PR ref. Refresh baselines through a separate reviewed change after the
intended state is observed. A snapshot alone does not prove data preservation or migration safety.

## Offline after snapshot

Capture `db/schema/after.json` externally, for example from disposable staging after your normal
migration runner finishes. Use `--analysis-evidence`. Supply the file as data in the checkout.
This example also supports fork PRs without live database secrets:

```yaml
name: Schema review
on: [pull_request, workflow_dispatch]
permissions:
  contents: read
  pull-requests: write
concurrency:
  group: schemasentry-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: true
jobs:
  assessment:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: Shellghostt/SchemaSentry/action@FULL_COMMIT_SHA
        id: schema
        with:
          after: db/schema/after.json
          migrations-dir: db/migrations/pending
          fail-on: high
          comment: auto
```

Replace `FULL_COMMIT_SHA` with a reviewed, published immutable revision; pin checkout under your
repository's dependency policy too. Serialize per PR to prevent concurrent comment creation and
older reports overwriting newer ones. Do not run untrusted PR scripts before a credential-bearing
assessment. Use the trusted remote Action revision: `uses: ./action` executes the checkout's code
and is appropriate only for controlled development tests without privileged secrets.

## Read-only live after state

Replace `after` with `database-url: ${{ secrets.SCHEMASENTRY_DATABASE_URL }}`. Use a read-only account
with catalog access, and allow live credentials only in trusted same-repository jobs. A live job
should have this condition:

```yaml
if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
```

The Action enforces the fork restriction even if a credential is accidentally supplied. Live capture
uses the baseline schema scope, read-only REPEATABLE READ and a five-second statement timeout. No SQL
migration is executed. Always supply credentials as GitHub secrets so runner-level input/env logging
is masked too; the Action cannot redact logging done by the workflow before it starts.

`pull_request_target`, unsupported events, GitHub Enterprise and alternate API hosts are refused.
Supported events are `pull_request`, `push` and `workflow_dispatch`. Forks may use offline evidence
and a read-only token; `auto` skips comment writes. Never switch to a privileged trigger to give
fork code secrets. For all runs, `comment: false` needs only `contents: read`. On a same-repository
PR, a denied requested comment write fails with exit 3.

## Inputs

| Input | Default and behavior |
|---|---|
| `baseline` | `db/schema/snapshot.json`, fetched at the pinned default-branch commit |
| `after` | Optional relative offline snapshot; exclusive with `database-url` |
| `database-url` | Optional secret for live capture; exclusive with `after` |
| `migration` | Optional one SQL evidence file |
| `migrations-dir` | Optional ordered SQL evidence directory; exclusive with `migration` |
| `hints` | Optional rename-hints v1 file |
| `default-schema` | `public`, binding for unqualified SQL names |
| `fail-on` | `high`; low/medium/high/critical; critical always blocks |
| `comment` | `auto`; true requires a same-repository PR; false disables comments |
| `token` | `github.token`; contents read, plus pull-requests write for comments |

After, migration and hints paths must be relative regular files inside the workspace. Links/reparse
points are refused. Directory mode reads up to 32 direct lowercase `.sql` files in lexicographic
filename order, with at most 1,024 directory entries. It joins evidence with explicit statement
separators, preserving transaction wrappers across files. Aggregate limits remain 256 KiB, 128
statements, 20,000 tokens and nesting 64. Unsupported statements stay visible/incomplete. Source
locations refer to the joined stream. Match this order to your external runner: the Action cannot
infer a framework's execution order. The CLI supports the same `compare --migrations-dir DIR`.

## Reports, comments and exits

The job summary and one `github-actions[bot]` PR comment contain a bounded projection: status,
threshold, highest risk, counts, baseline commit, the first 20 finding IDs/risks/objects and static
alternatives. SQL/defaults, free-form notices, error bodies and configured DSN/token values are
excluded or redacted. Dynamic Markdown, mentions and controls are escaped. Identifiers remain
visible and can be confidential. Unknown application secrets cannot be discovered automatically;
disable comments when that disclosure is inappropriate.

The versioned marker identifies the bot's own comment; user-authored copies cannot claim ownership.
Search is capped at ten pages of 100 comments and 2 MiB per response. A full tenth page or duplicate
bot markers requires manual cleanup. API errors, redirects and permission failures stop publication
rather than producing a silently successful check. Analysis failure replaces a prior report with a
fixed failure summary when publication is possible. No real GitHub comment is posted by local tests.

Raw JSON and Markdown reports are private files in fresh runner-temp directories, never uploaded
automatically. **They can contain schema secrets.** Review them before sharing or adding artifact
steps. Initial Action support is Ubuntu: private directory mode 0700 and file mode 0600.

| Output | Meaning |
|---|---|
| `assessment-exit-code` | 0 complete below threshold; 1 threshold crossed; 2 critical; 3 incomplete/tool failure |
| `exit-code` | Step exit; publication/output failures become 3, invalid usage is 4 |
| `analysis-status` | complete, incomplete or error |
| `overall-risk` | low/medium/high/critical, none or unknown |
| `baseline-sha` | Pinned commit, when analysis succeeds |
| `report-json`, `report-markdown` | Private raw file paths, when analysis succeeds |

The step fails on exits 1–4. Use a subsequent `if: always()` step to inspect outputs. Do not add
`continue-on-error` to a required gate without retaining failure in your workflow policy. Incomplete
analysis takes precedence over risk; `estimatedSeconds` remains null. [Validation](../docs/testing/m5-action.md)
distinguishes local HTTP/runtime checks from GitHub-hosted execution. [ADR 0006](../docs/adr/0006-m5-action-boundary.md)
records the boundary. No release or universal migration-safety claim is made.
