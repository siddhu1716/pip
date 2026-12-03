"""Local memory and the two explicit import/export paths for Desk Buddy."""
import os
import secrets
import sqlite3
import subprocess
import uuid
import json
from datetime import datetime
from pathlib import Path
from desktop_paths import data_root
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def default_home():
    return Path(os.getenv("DESKBUDDY_DATA_DIR") or (data_root() / "DeskBuddyPersonal"))


class Journal:
    def __init__(self, home):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.snapshot = self.home / "buddy-context.md"
        self.db = sqlite3.connect(self.home / "journal.sqlite", timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, time TEXT NOT NULL,
                kind TEXT NOT NULL, body TEXT NOT NULL, project TEXT NOT NULL, remote TEXT DEFAULT ''
            );
        """)
        if not self.get("pair"):
            self.set("pair", secrets.token_urlsafe(24))
        self.db.executescript("""CREATE TABLE IF NOT EXISTS project_checkpoint(
            id TEXT PRIMARY KEY, project TEXT NOT NULL, created_at TEXT NOT NULL, goal TEXT NOT NULL,
            state TEXT NOT NULL, blocker TEXT NOT NULL, resources TEXT NOT NULL, next_step TEXT NOT NULL,
            supersedes_id TEXT);
            CREATE INDEX IF NOT EXISTS project_checkpoint_project ON project_checkpoint(project);
        """)
        if not self.get("checkpoint_schema"):
            with self.db:
                for event in self.db.execute("SELECT * FROM events WHERE kind='Checkpoint' ORDER BY seq"):
                    self._checkpoint_version(event["uid"],event["project"],event["time"],event["body"])
                project, step = self.get("project"), self.get("next")
                if project and step and not self.checkpoints(project):
                    self._checkpoint_version(uuid.uuid4().hex, project, now(), step)
                self.db.execute("INSERT OR REPLACE INTO settings VALUES('checkpoint_schema','1')")
        self.export()

    def get(self, key):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else ""

    def set(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))

    def _event(self, kind, body, project):
        self.db.execute("INSERT INTO events(uid,time,kind,body,project) VALUES(?,?,?,?,?)",
                        (uuid.uuid4().hex, now(), kind, body, project))

    def add(self, kind, body):
        body = body.strip()
        if not body:
            raise ValueError("Write a little context first.")
        with self.db:
            self._event(kind, body, self.get("project"))
        self.export()

    def checkpoints(self, project):
        return self.db.execute("SELECT * FROM project_checkpoint WHERE project=? ORDER BY rowid DESC", (project,)).fetchall()

    def projects(self):
        return [row[0] for row in self.db.execute("SELECT project FROM project_checkpoint GROUP BY project ORDER BY max(rowid) DESC")]

    def _checkpoint_version(self, uid, project, stamp, step, goal="", state="", blocker="", resources=""):
        previous = self.db.execute("SELECT id FROM project_checkpoint WHERE project=? ORDER BY rowid DESC LIMIT 1", (project,)).fetchone()
        self.db.execute("INSERT INTO project_checkpoint VALUES(?,?,?,?,?,?,?,?,?)",
                        (uid,project,stamp,goal,state,blocker,resources,step,previous[0] if previous else None))

    def resume_project(self, project):
        rows = self.checkpoints(project)
        if not rows:
            raise ValueError("This project has no checkpoint.")
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)",
                                (("project",project),("next",rows[0]["next_step"])))
        self.export()
        return rows[0]

    def checkpoint(self, project, next_step, *, goal="", state="", blocker="", resources=""):
        project, next_step = project.strip(), next_step.strip()
        if not project or not next_step:
            raise ValueError("Add both a project and a next step.")
        with self.db:
            for key, value in (("project", project), ("next", next_step)):
                self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))
            self._event("Checkpoint", next_step, project)
            self._checkpoint_version(uuid.uuid4().hex, project, now(), next_step, goal, state, blocker, resources)
        self.export()

    def change_focus(self, active, source, deadline=None):
        """Update the journal inside the caller's write transaction."""
        if bool(self.get("focus_since")) == active:
            return False
        self.db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)",
                            (("focus_since", now() if active else ""),
                             ("focus_deadline", str(deadline) if active and deadline else "")))
        self._event("Focus", ("Started" if active else "Finished") + " · " + source, self.get("project"))
        return True

    def focus(self, active, source, deadline=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            changed = self.change_focus(active, source, deadline)
        if changed:
            self.export()

    def expire_focus(self, timestamp):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            deadline = self.get("focus_deadline")
            changed = bool(deadline) and float(deadline) <= timestamp and self.change_focus(False, "Timer")
        if changed:
            self.export()
        return changed

    def rows(self, term="", limit=200):
        return self.db.execute("""SELECT * FROM events
            WHERE instr(lower(body || ' ' || project || ' ' || kind),lower(?)) > 0
            ORDER BY seq DESC LIMIT ?""", (term.strip(), limit)).fetchall()

    def export(self):
        heading = self.get("project") or "No project set yet"
        next_step = self.get("next") or "No checkpoint saved yet"
        rows = ["# Desk Buddy context", "", f"Updated {now()}", "", f"Current project: {heading}",
                f"Resume with: {next_step}", f"Desk focus: {self.get('focus_since') or 'off'}",
                "", "## Recent journal (newest first)", ""]
        for item in self.rows(limit=40):
            rows.append(f"- {item['time']} | {item['kind']} | {item['project']} | {item['body']}")
        temp = self.snapshot.with_suffix(".tmp")
        temp.write_text("\n".join(rows) + "\n", encoding="utf-8")
        os.replace(temp, self.snapshot)

    def mark_sent(self, uid, status):
        with self.db:
            self.db.execute("UPDATE events SET remote=? WHERE uid=?", (status, uid))


def git_context(directory):
    def git(*args):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        run = subprocess.run(["git", "-C", directory, *args], capture_output=True,
                             encoding="utf-8", errors="replace", timeout=7, creationflags=flags)
        if run.returncode:
            raise ValueError("Choose an existing Git working tree.")
        return run.stdout.strip()
    root = Path(git("rev-parse", "--show-toplevel")).name
    branch = git("branch", "--show-current") or "detached HEAD"
    status = git("--no-optional-locks", "status", "--short", "--untracked-files=normal")
    return f"{root} · {branch} · {len(status.splitlines())} changed paths"


def cloud_request(key, namespace, action, payload):
    if not key.strip() or not namespace.strip():
        raise ValueError("Enter a Supermemory key and namespace in Connections.")
    url = "https://api.supermemory.ai/ns/" + quote(namespace.strip(), safe="") + "/" + action
    req = Request(url, data=json.dumps(payload).encode(), method="POST",
                  headers={"Authorization": "Bearer " + key.strip(), "Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=15) as res:
            return json.load(res)
    except HTTPError as exc:
        raise ValueError(f"Supermemory returned HTTP {exc.code}. Check the key, namespace permissions and quota.") from None


def upload(key, namespace, row):
    response = cloud_request(key, namespace, "document", {
        "id": "deskbuddy-" + row["uid"], "content": row["body"],
        "date": row["time"], "metadata": {"project": row["project"], "kind": row["kind"]},
        "taskType": "memory"})
    if not response.get("id") or response.get("status") == "failed":
        raise ValueError("Supermemory did not accept this memory. Your local entry is saved.")
    return response.get("status", "accepted")


def recall(key, namespace, query):
    result = cloud_request(key, namespace, "search", {"query": query, "limit": 8})
    return [r.get("memory") or r.get("chunk") for r in result["results"] if r.get("memory") or r.get("chunk")]
