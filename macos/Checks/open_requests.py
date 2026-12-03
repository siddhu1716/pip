"""Exercise natural open requests through the typed composer and the spoken-turn handler."""
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch
from uuid import uuid4

from buddy import App


def check(root):
    app = App(tk.Tk(), root / "profile")
    bench = root / "brass" / "Hinge"
    lamp = root / "copper" / "Hinge"
    bench.mkdir(parents=True)
    lamp.mkdir(parents=True)
    app.j.set("cli_sessions", json.dumps({name: ["Copilot", str(folder), str(uuid4())]
                                        for name, folder in (("Bench lamp", bench), ("Shelf lamp", lamp))}))
    app.j.checkpoint("Bench lamp", "Fit a caliper")
    app.library.message("Blue caliper diagram", project="Bench lamp")
    app.library.link("https://example.org/hinge", note="Hinge reference")
    app.mini.quick_chat(write=True)
    def typed(text):
        app.pocket_draft.set(text)
        app.mini.panel.submit()
        return app.pocket_message.get()

    def spoken(text):
        replies = []
        app.spoken_question(text, replies.append)
        return replies[-1]

    try:
        with ExitStack() as stack:
            opened = stack.enter_context(patch("subprocess.run"))
            opened.return_value.returncode = 0
            browser = stack.enter_context(patch("desk_actions.webbrowser.open", return_value=True))
            stack.enter_context(patch.object(app, "speak_reply"))
            stack.enter_context(patch.object(app, "ask_model", side_effect=AssertionError("Unexpected model turn")))
            stack.enter_context(patch("windows_actions.filedialog.askdirectory", side_effect=AssertionError("Unexpected file picker")))
            for ask in (spoken, typed):
                assert ask("Hey Pip, could you open V.S. Code, please?") == "Opened VS Code."
                opened.assert_called_with(["/usr/bin/open", "-a", "Visual Studio Code"])
                assert "Finder" in ask("Open my project folder")
                opened.assert_called_with(["/usr/bin/open", "-a", "Finder", str(bench)])
                assert "Finder" in ask("Open my projects folder.")
                opened.assert_called_with(["/usr/bin/open", "-a", "Finder", str(bench)])
                assert "open this" in ask("Find my blue caliper")
                assert ask("Open this.") == "Blue caliper diagram"
                assert "open this" in ask("Find my hinge reference")
                assert "Opened" in ask("Please open that link")
                browser.assert_called_with("https://example.org/hinge")
            assert "What would you like" in typed("Open this")
            assert spoken("Visual Studio Code") == "Opened VS Code."
            app.j.checkpoint("No linked workspace", "Pick the right folder")
            assert "Which project folder" in spoken("Open my project folder")
            assert "Finder" in typed("Shelf lamp")
            opened.assert_called_with(["/usr/bin/open", "-a", "Finder", str(lamp)])
            assert "Which folder" in typed("Open Hinge in VS Code")
            assert "VS Code" in spoken("copper")
            opened.assert_called_with(["/usr/bin/open", "-a", "Visual Studio Code", str(lamp)])
            assert "Which project folder" in typed("Open my project folder")
            before = opened.call_count
            assert "ancel" in spoken("Never mind")
            assert opened.call_count == before
            assert "What would you like" in spoken("Open that")
            assert typed("Blue caliper diagram") == "Blue caliper diagram"
            assert "Which project folder" in typed("Open my project folder")
            assert spoken("Could you open VS Code?") == "Opened VS Code."
            assert app.actions.pending_folder is None
            print("Typed and spoken editor, Finder, saved original, ambiguity, short replies and cancellation passed.")
    finally:
        app.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
