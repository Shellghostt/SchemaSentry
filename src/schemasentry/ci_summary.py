"""Public allowlist projection. Raw assessment evidence stays private."""

from __future__ import annotations

import re
from contextlib import suppress
from urllib.parse import quote, quote_plus, unquote

from psycopg.conninfo import conninfo_to_dict

from schemasentry.assessment import Report
from schemasentry.github import MARKER
from schemasentry.registry import public_rules
from schemasentry.report import escape_markdown


def secret_values(dsn: str, token: str) -> tuple[str, ...]:
    values = {dsn, token}
    if dsn:
        with suppress(Exception):
            values.update(
                str(value) for value in conninfo_to_dict(dsn).values() if value is not None
            )
    values.discard("")
    values |= {unquote(value) for value in values}
    values |= {quote(value, safe="") for value in values}
    values |= {quote_plus(value, safe="") for value in values}
    values |= {
        re.sub(r"%[0-9A-Fa-f]{2}", lambda match: match[0].lower(), value) for value in values
    }
    return tuple(sorted(values, key=len, reverse=True))


def public_summary(report: Report | None, sha: str, secrets: tuple[str, ...]) -> str:
    def visible(value: str) -> str:
        for secret in secrets:
            value = value.replace(secret, "[redacted]")
        # Object names cannot exhaust the comment or inject mentions/control syntax.
        return escape_markdown(value[:300]).replace("@", "&#64;")

    lines = [MARKER, "## SchemaSentry assessment", ""]
    if report is None:
        lines.append("Analysis or publication failed. No successful check is available.")
    else:
        lines.extend(
            [
                f"Analysis: **{report.analysis_status}**; threshold: **{report.threshold}**; "
                f"overall risk: **{report.overall_risk or 'none'}**.",
                f"Findings: {len(report.findings)}; notices: {len(report.notices)}.",
                "",
            ]
        )
        rules = {rule.rule_id: rule for rule in public_rules()}
        for finding in report.findings[:20]:
            rule = rules[finding.rule_id]
            name = visible(f"{finding.schema_name}.{finding.table}.{finding.object}")
            lines.append(f"- **{finding.rule_id} / {finding.final_risk}** — {name}")
            if rule.safe_alternative:
                lines.append("  " + visible(rule.safe_alternative))
        if len(report.findings) > 20:
            lines.append(
                f"{len(report.findings) - 20} additional findings omitted from this summary."
            )
    lines.extend(
        [
            "",
            "Baseline default-branch commit: " + visible(sha or "unavailable") + ".",
            "",
            "SQL is never executed. This is an evidence-based risk report, not a safety guarantee.",
            "Private raw reports may contain schema secrets; review them before sharing.",
        ]
    )
    return "\n".join(lines) + "\n"
