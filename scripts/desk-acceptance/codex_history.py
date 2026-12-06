"""Compare two real Codex sessions with Pip in a temporary, credential-free profile."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop/provider"))
from reader import codex_pages


class LocalReply(BaseHTTPRequestHandler):
    """An inert local model reply lets the provider persist a real completed turn."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        response = {"id": "resp_fixture", "object": "response", "model": "fixture"}
        item = {
            "id": "msg_fixture",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "OK", "annotations": []}],
        }
        for event in [
            {
                "type": "response.created",
                "response": dict(response, status="in_progress"),
            },
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {
                "type": "response.completed",
                "response": dict(response, status="completed", output=[item]),
            },
        ]:
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    def log_message(self, fmt, *args):
        pass


def verify(owner, command, root):
    messages = queue.Queue()

    def read():
        for line in owner.stdout:
            messages.put(json.loads(line))
        messages.put(None)

    threading.Thread(target=read, daemon=True).start()
    request_id = 0

    def until(predicate):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            packet = messages.get(timeout=max(0.01, deadline - time.monotonic()))
            if packet is None:
                raise RuntimeError("Codex disconnected")
            if predicate(packet):
                return packet
        raise TimeoutError("Codex did not finish the fixture")

    def call(method, params):
        nonlocal request_id
        request_id += 1
        request = {"method": method, "id": request_id, "params": params}
        owner.stdin.write((json.dumps(request) + "\n").encode())
        owner.stdin.flush()
        reply = until(lambda packet: packet.get("id") == request_id)
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error'].get('message')}")
        return reply["result"]

    call(
        "initialize",
        {"clientInfo": {"name": "pip_fixture", "version": "1"}, "capabilities": {}},
    )
    owner.stdin.write(b'{"method":"initialized"}\n')
    owner.stdin.flush()
    projects = {}
    for name in ("Moss", "Orchid"):
        cwd = root / name
        cwd.mkdir()
        thread = call(
            "thread/start",
            {
                "cwd": str(cwd),
                "ephemeral": False,
                "sandbox": "read-only",
                "approvalPolicy": "never",
            },
        )["thread"]["id"]
        projects[thread] = name
        call(
            "turn/start",
            {"threadId": thread, "input": [{"type": "text", "text": "Local fixture"}]},
        )
        event = until(
            lambda p: (
                p.get("method") == "turn/completed"
                and p["params"]["threadId"] == thread
            )
        )
        assert event["params"]["turn"]["status"] == "completed"
        call("thread/name/set", {"threadId": thread, "name": "Coding fixture"})
    listed = call("thread/list", {"limit": 100, "modelProviders": []})["data"]
    assert {item["id"] for item in listed} == set(projects)
    for _ in range(2):
        rows = codex_pages(command)
        assert {r["id"]: Path(r["project"]).name for r in rows} == projects
        assert all(
            r["title"] == "Coding fixture" and r["status"] == "unknown" for r in rows
        )
    print(
        "Pip found both provider IDs and projects after two reader starts. The independent runtime reported last-known activity."
    )


def main():
    exe = shutil.which("codex.exe")
    if not exe:
        raise SystemExit("Install the Windows Codex CLI to run this provider test.")
    command = [exe, "app-server", "--listen", "stdio://"]
    with (
        tempfile.TemporaryDirectory(prefix="pip-codex-fixture-") as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as server,
    ):
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        (home / "config.toml").write_text(
            'model_provider="fixture"\nmodel="fixture"\n[model_providers.fixture]\n'
            f'name="Local fixture"\nbase_url="http://127.0.0.1:{server.server_port}/v1"\n'
            'wire_api="responses"\n[analytics]\nenabled=false\n[feedback]\nenabled=false\n'
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with (
                patch.dict(os.environ, {"CODEX_HOME": str(home)}),
                subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    cwd=root,
                ) as owner,
            ):
                try:
                    verify(owner, command, root)
                finally:
                    owner.kill()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
