"""Save two similar projects in one process and resume the intended one in a new desktop process."""
from pathlib import Path
import sys
import time
import tkinter as tk
from unittest.mock import patch

from PIL import Image
from buddy import App
from workspace_tools import linked_sessions

PROJECTS = {"Bench lamp": ("Measure the hinge sleeve", "Match the copper sleeve", "red"),
            "Shelf lamp": ("Measure the hinge pin", "Match the brass pin", "green")}


def check(home, phase):
    app = App(tk.Tk(), home / "desk")
    try:
        if phase == "prepare":
            for name, (step, reason, color) in PROJECTS.items():
                folder = home / name
                folder.mkdir()
                screenshot = folder / "hinge.png"
                Image.new("RGB", (24, 16), color).save(screenshot)
                app.j.checkpoint(name, step)
                app.library.file(screenshot, note=reason, project=name)
                with patch("workspace_tools.executable", return_value="/fixture/copilot"), patch("macos.workspace.terminal") as terminal:
                    assert app.actions.handle(f"Start a new Copilot session named {name} in {folder}", lambda _: None)
                    terminal.assert_called_once()
            return
        app.mini.populate_menu()
        app.mini.resume_menu.invoke("Bench lamp")
        app.root.update()
        assert app.j.get("next") == PROJECTS["Bench lamp"][0]
        app.open_save_hint()
        item = app.saved.selected()
        assert item["project"] == "Bench lamp" and item["note"] == "Match the copper sleeve"
        with patch("saves_ui.open_item") as opened:
            app.saved.open_original()
            original = opened.call_args.args[0]
            assert original.read_bytes() == (home / "Bench lamp/hinge.png").read_bytes()
        with patch("workspace_tools.executable", return_value="/fixture/copilot"), patch("macos.workspace.terminal") as terminal:
            app.actions.handle("Resume Copilot session Bench lamp", lambda _: None)
            terminal.assert_called_once_with("/fixture/copilot", str(home / "Bench lamp"),
                                             ["--resume", linked_sessions(app)["Bench lamp"][2]])
        app.mini.quick_chat(write=True)
        panel = app.mini.panel
        with patch("devices.visible_exclusion", return_value=False), patch("macos.desktop.screen_frame",
                  return_value=(Image.new("RGB", (160, 100), "green"), 0, 0)), patch.object(app, "task") as worker:
            panel.menu.invoke("Circle something…")
            deadline = time.monotonic() + 5
            while not app.root.grab_current() and time.monotonic() < deadline:
                app.root.update()
                time.sleep(.01)
            overlay = app.root.grab_current()
            assert overlay is not None
            app.toggle_capture_pause()
            assert not overlay.winfo_exists() and app.actions.region is None
            assert not app.actions.selecting
            worker.assert_not_called()
        print("Resumed the correct checkpoint, opened the original and its linked session, and cancelled the visual request.")
    finally:
        app.close()


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), sys.argv[2])
