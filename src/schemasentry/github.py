"""Bounded GitHub.com REST boundary; no response/error body is logged."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from schemasentry.errors import ToolError

MARKER = "<!-- schemasentry:assessment:v1 -->"
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class GitHub:
    def __init__(
        self,
        repository: str,
        token: str,
        *,
        base_url: str = "https://api.github.com",
        deadline: float | None = None,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not token:
            raise ToolError("GitHub repository and token are required")
        self.prefix = base_url + "/repos/" + repository
        self.token = token
        self.deadline = deadline if deadline is not None else time.monotonic() + 55
        self.opener = urllib.request.build_opener(_NoRedirect())

    def request(
        self,
        suffix: str,
        *,
        body: dict[str, str] | None = None,
        method: str = "GET",
        raw: bool = False,
    ) -> bytes:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ToolError("GitHub request deadline exceeded")
        request = urllib.request.Request(
            self.prefix + suffix,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={
                "Accept": "application/vnd.github.raw+json"
                if raw
                else "application/vnd.github+json",
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "SchemaSentry-Action/1",
            },
        )
        limit = MAX_SNAPSHOT_BYTES if raw else 2 * 1024 * 1024
        try:
            with self.opener.open(request, timeout=min(10, remaining)) as response:
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise ToolError("GitHub response exceeds its bound")
                return bytes(data)
        except urllib.error.HTTPError as exc:
            exc.close()
            raise ToolError("GitHub API request was refused") from None
        except (OSError, ValueError):
            raise ToolError("GitHub API request failed") from None

    def document(self, suffix: str) -> Any:
        try:
            return json.loads(self.request(suffix))
        except (ValueError, UnicodeError):
            raise ToolError("GitHub returned invalid JSON") from None

    def baseline(self, path: str) -> tuple[bytes, str]:
        metadata = self.document("")
        branch = metadata.get("default_branch") if isinstance(metadata, dict) else None
        if not isinstance(branch, str) or not branch or len(branch) > 1024:
            raise ToolError("GitHub default branch is unavailable")
        commit = self.document("/commits/" + urllib.parse.quote(branch, safe=""))
        sha = commit.get("sha") if isinstance(commit, dict) else None
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ToolError("GitHub default-branch commit is unavailable")
        data = self.request(
            "/contents/" + urllib.parse.quote(path, safe="/") + "?ref=" + sha, raw=True
        )
        return data, sha

    def comment(self, number: int, body: str) -> None:
        if number <= 0 or not body.startswith(MARKER + "\n") or len(body.encode()) > 60_000:
            raise ToolError("invalid bounded PR comment")
        matches: list[int] = []
        for page in range(1, 11):
            comments = self.document(f"/issues/{number}/comments?per_page=100&page={page}")
            if not isinstance(comments, list) or len(comments) > 100:
                raise ToolError("invalid GitHub comments response")
            for item in comments:
                if not isinstance(item, dict):
                    raise ToolError("invalid GitHub comment")
                user = item.get("user", {})
                text = item.get("body")
                if (
                    isinstance(user, dict)
                    and user.get("login") == "github-actions[bot]"
                    and user.get("type") == "Bot"
                    and isinstance(text, str)
                    and text.startswith(MARKER + "\n")
                ):
                    identifier = item.get("id")
                    if type(identifier) is not int or identifier <= 0:
                        raise ToolError("invalid GitHub comment ID")
                    matches.append(identifier)
            if len(comments) < 100:
                break
        else:
            raise ToolError("GitHub comments exceed ten pages")
        if len(matches) > 1:
            raise ToolError("multiple SchemaSentry bot comments require manual cleanup")
        if matches:
            self.request(f"/issues/comments/{matches[0]}", body={"body": body}, method="PATCH")
        else:
            self.request(f"/issues/{number}/comments", body={"body": body}, method="POST")
