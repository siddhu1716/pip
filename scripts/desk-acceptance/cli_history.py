"""Exercise real Claude Code or Copilot CLI history and resume against a local reply."""

import argparse
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from unittest.mock import patch

from codex_history import LocalReply
from reader import discover


class ClaudeReply(LocalReply):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        message = {
            "id": "msg_fixture",
            "type": "message",
            "role": "assistant",
            "model": request.get("model", "fixture"),
            "content": [{"type": "text", "text": "OK"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 5, "output_tokens": 1},
        }
        self.send_response(200)
        if not request.get("stream"):
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(message).encode())
            return
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for kind, data in [
            ("message_start", {"message": dict(message, content=[], stop_reason=None)}),
            (
                "content_block_start",
                {"index": 0, "content_block": {"type": "text", "text": ""}},
            ),
            (
                "content_block_delta",
                {"index": 0, "delta": {"type": "text_delta", "text": "OK"}},
            ),
            ("content_block_stop", {"index": 0}),
            (
                "message_delta",
                {
                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                    "usage": {"output_tokens": 1},
                },
            ),
            ("message_stop", {}),
        ]:
            self.wfile.write(
                (
                    f"event: {kind}\ndata: "
                    + json.dumps(dict(data, type=kind))
                    + "\n\n"
                ).encode()
            )


def verify(source, executable, root, url):
    home = root / "profile"
    home.mkdir()
    names = ("Orchid", "Moss")
    settings = (
        dict(
            CLAUDE_CONFIG_DIR=str(home),
            ANTHROPIC_BASE_URL=url,
            ANTHROPIC_API_KEY="local-fixture",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            DISABLE_AUTOUPDATER="1",
        )
        if source == "claude"
        else dict(
            COPILOT_HOME=str(home),
            COPILOT_CACHE_HOME=str(root / "cache"),
            COPILOT_OFFLINE="true",
            COPILOT_PROVIDER_TYPE="openai",
            COPILOT_PROVIDER_WIRE_API="responses",
            COPILOT_PROVIDER_BASE_URL=url + "/v1",
            COPILOT_MODEL="fixture",
        )
    )
    args = (
        [
            "--name",
            "Coding fixture",
            "--model",
            "sonnet",
            "--tools",
            "",
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--output-format",
            "json",
        ]
        if source == "claude"
        else ["--no-auto-update", "--no-ask-user", "--no-custom-instructions"]
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("COPILOT_", "CLAUDE", "ANTHROPIC_", "GH_TOKEN", "GITHUB_TOKEN")
        )
    }
    with patch.dict(os.environ, dict(env, **settings), clear=True):

        def turn(project, resume=None):
            command = [executable, *args]
            if resume:
                command.extend(["--resume", resume])
            subprocess.run(
                [*command, "-p", "Reply OK"],
                cwd=project,
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=65,
            )

        for name in names:
            project = root / name
            project.mkdir()
            turn(project)
        rows, _ = discover(source, {})
        assert len(rows) == 2 and {Path(r["project"]).name for r in rows} == set(names)
        assert len({r["title"] for r in rows}) == 1
        assert all(r["status"] == "turnFinished" for r in rows)
        original_id = rows[0]["id"]
        cache = {r["id"]: r for r in rows}
        turn(rows[0]["project"], original_id)
        after, _ = discover(source, cache)
        assert {r["id"] for r in after} == set(cache)
        resumed = next(r for r in after if r["id"] == original_id)
        assert resumed["signature"] != cache[original_id]["signature"]
        assert resumed["status"] == "turnFinished"
        print(
            f"{source}: both externally started projects were found and the original session advanced on resume."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("claude", "copilot"))
    parser.add_argument("--executable", type=Path)
    args = parser.parse_args()
    exe = (
        str(args.executable.resolve())
        if args.executable
        else shutil.which(args.source + ".exe")
    )
    if not exe:
        parser.error("Supply the installed provider executable.")
    handler = ClaudeReply if args.source == "claude" else LocalReply
    with (
        tempfile.TemporaryDirectory(prefix="pip-cli-fixture-") as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            verify(
                args.source, exe, Path(tmp), f"http://127.0.0.1:{server.server_port}"
            )
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
