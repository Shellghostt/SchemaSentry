"""Owned local REST oracle shared by Action tests and the resource workload."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from schemasentry.github import MARKER, GitHub

SHA = "a" * 40
TOKEN = "synthetic_ACTION_TOKEN_DO_NOT_PRINT"


class Oracle:
    def __init__(self) -> None:
        self.baseline = (
            Path(__file__).resolve().parents[1]
            / "tests/corpus-m4/0064-index-concurrent-build/before.json"
        ).read_bytes()
        self.comments: list[dict[str, Any]] = []
        self.requests: list[tuple[str, str, Any]] = []
        self.deny = False
        self.redirect = False


@contextmanager
def api(oracle: Oracle) -> Iterator[GitHub]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            pass

        def do_GET(self) -> None:
            oracle.requests.append(("GET", self.path, self.headers.get("Authorization")))
            assert self.headers.get("Authorization") == "Bearer " + TOKEN
            if self.path == "/repos/owner/repo":
                data: Any = {"default_branch": "main/trusted"}
            elif self.path == "/repos/owner/repo/commits/main%2Ftrusted":
                data = {"sha": SHA}
            elif self.path.startswith("/repos/owner/repo/contents/"):
                assert self.path.endswith("?ref=" + SHA)
                if oracle.redirect:
                    self.send_response(302)
                    self.send_header("Location", "/credential-trap")
                    self.end_headers()
                    return
                self.send(oracle.baseline)
                return
            elif "/comments?" in self.path:
                page = int(self.path.rsplit("page=", 1)[1])
                data = oracle.comments[(page - 1) * 100 : page * 100]
            else:
                raise AssertionError(self.path)
            self.send(json.dumps(data).encode())

        def send(self, data: bytes, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def write_comment(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            oracle.requests.append((self.command, self.path, body))
            if oracle.deny:
                self.send(TOKEN.encode(), 403)
                return
            if self.command == "POST":
                oracle.comments.append(bot(101, body["body"]))
            else:
                identifier = int(self.path.rsplit("/", 1)[1])
                next(item for item in oracle.comments if item["id"] == identifier)["body"] = body[
                    "body"
                ]
            self.send(b"{}")

        do_POST = write_comment
        do_PATCH = write_comment

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield GitHub("owner/repo", TOKEN, base_url=f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def bot(identifier: int, body: str = MARKER + "\nold") -> dict[str, Any]:
    return {"id": identifier, "body": body, "user": {"login": "github-actions[bot]", "type": "Bot"}}
