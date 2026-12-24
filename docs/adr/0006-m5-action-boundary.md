# ADR 0006 — Bounded GitHub Action integration

- Status: accepted before M5 implementation
- Date: 2026-12-25
- Extends: ADR 0005; preserves M1–M4 models, reviewed rules and exit codes

M4 is merged at `e96294e`. M5 implements SS-026–SS-028. It never applies SQL or predicts
an after state. The Action compares the committed default-branch baseline with either a
read-only observed database or an explicit after snapshot supplied as data.

## Action and trust

Publish a composite Action at `action/action.yml`, using Python 3.12 and an isolated venv.
Install the trusted Action revision with hashed runtime dependencies; never install the caller's
checkout, run its scripts or interpolate inputs into shell commands. Inputs travel through env.
Initial supported runner is Ubuntu; no Windows/macOS Action claim follows from Python portability.

`baseline` defaults to `db/schema/snapshot.json`. Resolve the caller repository's default branch
through GitHub.com REST, pin its current commit and fetch that exact baseline as bounded data.
Do not trust a PR's replacement baseline or execute git configuration/hooks from its checkout.
The API token requires contents read, and pull-requests write when comments are enabled.
Use verified HTTPS, reject redirects, bound responses/pages and use request deadlines.
GHES and arbitrary API hosts are outside the initial scope.

Accept `database-url` or `after` exclusively, `migration` or `migrations-dir` exclusively,
optional `hints`, `default-schema`, `fail-on` and `comment` (auto/true/false).
Repository input paths stay inside the workspace, with links/reparse points rejected.
Reject `pull_request_target`. Fork PRs may use offline evidence but never live credentials or
comment writes. `auto` skips comments outside same-repository PRs; explicit true requires one.
Never broaden workflow permissions or fetch secrets for forks.

## Reports and comments

Assessment exits remain 0/1/2/3/4. Always expose the assessment exit independently of publication
failure; a publication/output failure makes the step fail with 3. A stable versioned marker
identifies one github-actions bot comment per PR. Paginate, create when absent, update in place
when present and reject ambiguous duplicates. User comments cannot impersonate the bot.
Consumers must serialize runs per PR to prevent concurrent create races and stale updates.

Comments and job summaries use a bounded allowlisted projection: status, threshold, risk,
counts, baseline commit, finding IDs/risks/objects and static remediation advice. Omit raw SQL,
defaults, free-form notices, exception/HTTP bodies and DSNs. Escape Markdown/control characters
and redact configured token/DSN components, including encoded forms. Unknown application secrets
cannot be discovered automatically; private raw report files must not be published blindly.
No reports or DB/API exceptions are printed to logs. An analysis failure publishes a fixed failure
summary when the verified context permits it, avoiding a stale clean comment.

Store raw bounded JSON/Markdown reports only in a fresh private runner-temp directory, expose
their paths and controlled status outputs through GitHub env files, never include them in comments
or upload artifacts automatically. Files may contain schema secrets; document this explicitly.

## Migration directory

Add optional `compare --migrations-dir` without changing single-file behavior. Read up to 32
direct regular `.sql` files in lexicographic filename order, with at most 1,024 directory entries.
Reject empty directories, links and unsafe boundaries. Join SQL with explicit newline/semicolon
separators and apply the existing aggregate 256 KiB/128 statements/20,000 tokens/64 nesting limits.
These are requested secondary evidence, not proof of a framework's execution order. Transaction
wrappers span the ordered files; unsupported statements stay visible and incomplete.

## Verification

Preserve the 68 reviewed rule cases, schemas and exact existing outputs. Test the Action's actual
HTTP request boundary against an owned local server, including create/update, pagination, bot
ownership, denied writes, truncation, redirects and credential silence. Test CLI directory parity,
transactions and limits. Run canonical test/lint/type/build/docs/audit, installed-runtime checks,
real disposable PG capture and a 500-table complete Action workload under the unchanged 60 s
budget. Report setup/network timing scope, resources, skips and unpublished CI honestly.
Small commits remain local until publication is requested; no release or merge is authorized.
