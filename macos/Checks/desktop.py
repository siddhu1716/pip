"""Run against the Desktop resource directory from the built app."""
from pathlib import Path
import sqlite3
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

from buddy import App
from macos.launch import DesktopInstance, copy_checkpoint
from macos.migrate import import_preview


def check(home):
    legacy = home / "previous"
    legacy.mkdir()
    old = sqlite3.connect(legacy / "library.sqlite3")
    with old:
        old.executescript("""
            CREATE TABLE saves(id INTEGER PRIMARY KEY, body TEXT);
            INSERT INTO saves VALUES(1,'Saffron brass hinge');
            CREATE TABLE checkpoint(id INTEGER PRIMARY KEY, project TEXT, step TEXT);
            INSERT INTO checkpoint VALUES(1,'Desk lamp','Measure the hinge');
            CREATE TABLE focus_sessions(id INTEGER PRIMARY KEY,project TEXT,step TEXT,started REAL,deadline REAL,ended REAL);
            """)
        old.execute("INSERT INTO focus_sessions VALUES(1,'Desk lamp','Measure the hinge',?,?,NULL)",
                    (time.time()-20, time.time()+1480))
    old.close()
    profile = home / "desk"
    owner, duplicate = DesktopInstance(profile), DesktopInstance(profile)
    with owner.lock, duplicate.lock:
        assert owner.acquire() and not duplicate.acquire()
        assert owner.requested() and not owner.requested()
    import_preview(legacy, profile)
    import_preview(legacy, profile)
    root = tk.Tk()
    app = App(root, profile)
    try:
        assert app.active and 1400 < app.focus_remaining() <= 1480
        assert len(app.j.checkpoints("Desk lamp")) == 1
        migrated = app.library.search("saffron")
        assert len(migrated) == 1
        app.library.message("Desk lamp Measure the hinge", project="Another project")
        app.refresh_save_hint()
        assert app.hint_id == migrated[0]["id"]
        app.set_focus(False, "Desk")
        assert app.hint_id is None
        with patch.object(app, "copy") as clipboard:
            copy_checkpoint(app)
            clipboard.assert_called_once_with("Pip checkpoint\nProject: Desk lamp\nNext step: Measure the hinge")
        app.mini.quick_chat(write=True)
        assert app.mini.panel.visible
        app.pocket_draft.set("Keep this draft")
        app.mini.panel.dismiss()
        app.mini.quick_chat(write=True)
        assert app.mini.panel.entry.get() == "Keep this draft"
        responses = []
        for command in ["finish focus","start focus for 50 minutes", "save a note: Copper hinge template",
                        "Today's save", "Where did I leave off?", "/find copper"]:
            assert app.actions.handle(command, responses.append)
        assert 2990 < app.focus_remaining() <= 3000
        assert "Measure the hinge" in responses[-2]
        assert "Copper hinge" in responses[-1]
        app.open_tab(app.desk)
        root.after(400, root.quit)
        root.mainloop()
        assert {app.book.tab(i, "text") for i in app.book.tabs()} == {
            "Desk", "Saves", "Journal", "Talk", "Meetings", "iPhone", "Connections", "Inbox"}
        with patch.object(app, "read_window") as help_window:
            next(child for child in app.phone.winfo_children()
                 if isinstance(child, tk.Button) and child.cget("text") == "Phone setup").invoke()
            title, instructions = help_window.call_args.args
            assert title == "Phone setup"
            assert all(text in instructions for text in ("My Pip", "Scan same dock to finish", "Lost dock recovery"))
        app.accessibility.poll()
        fields = {e.accessibilityLabel(): e for e in app.accessibility.groups[root].accessibilityChildren()}
        fields["Next action"].setAccessibilityValue_("Check the fit")
        assert fields["Save checkpoint"].accessibilityPerformPress()
        root.update_idletasks()
        assert app.j.get("next") == "Check the fit"
        with patch("windows_actions.subprocess.run") as opened:
            opened.return_value.returncode = 0
            app.actions.handle(f"Open VS Code in {home}", responses.append)
            opened.assert_called_once_with(["/usr/bin/open", "-a", "Visual Studio Code", str(home.resolve())])
        app.open_board_preview()
        assert app.board_preview.winfo_exists()
        print("Mac desktop acceptance passed for migration, timer, checkpoint handoff, shortcuts UI, recall, accessibility, workspace and virtual board.")
    finally:
        app.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
