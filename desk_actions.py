"""Actions shared by the floating pet, desk, and reply pipeline."""

from pathlib import Path
import os
from desktop_paths import open_item
import re
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import simpledialog
import webbrowser

RECALL = re.compile(
    r"^(?:/find\s+|(?:find|show|bring back|pull up)\s+(?:me\s+)?|(?:what|where) (?:was|is) (?:that|the)\s+)",
    re.I,
)
PREF = re.compile(r"^(?:remember (?:that )?)?(?:i prefer |my preference is )(.+)", re.I)


class DeskActions:
    def __init__(self, app):
        self.app = app
        self.region = None
        self.region_version = 0
        self.selecting = False
        self.cancel_selection = None
        self.matches = []
        self.shown_match = None
        self.awaiting_open_name = False
        self.pending_folder = None
        self.provider = tk.StringVar(app.root, value=app.j.get("brain") or "local")

    def mode(self):
        return self.provider.get()

    def routes_locally(self):
        return self.mode() == "local" and self.app.j.get("router_enabled") == "on"

    def provider_menu(self, menu):
        sub = tk.Menu(menu, tearoff=False)
        for value, name in (
            ("local", "This laptop · llama.cpp"),
            ("openai", "OpenAI API · online"),
            ("codex", "Codex account · online text"),
        ):
            sub.add_radiobutton(
                label=name,
                variable=self.provider,
                value=value,
                command=lambda: self.app.j.set("brain", self.mode()),
            )
        sub.add_separator()
        sub.add_command(label="Install or start local AI", command=self.start_model)
        menu.add_cascade(label="Reply provider", menu=sub)

    def start_model(self):
        script = Path(__file__).parent / "scripts" / "setup_local.py"

        def run():
            result = subprocess.run(
                [sys.executable, str(script), "--start"],
                capture_output=True,
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode:
                raise ValueError((result.stderr or result.stdout)[-400:])
            return "Local AI is ready."

        self.app.pocket_message.set("Preparing local AI…")
        self.app.task(
            "Preparing local AI",
            run,
            self.app.pocket_message.set,
            self.app.pocket_message.set,
        )

    def capture_window(self, hwnd):
        if self.app.j.get("screen_help") == "off":
            return self.app.tell("Screen help is off. Enable it in Set up Pip.")
        from PIL import ImageGrab
        from devices import window_context, excluded_window
        def grab():
            if sys.platform == "darwin":
                from macos.desktop import snapshot
                return snapshot("window", hwnd)
            return ImageGrab.grab(window=hwnd)

        if self.app.capture_paused() or excluded_window(window_context(hwnd), self.app.excluded_apps):
            return self.app.tell("Capture is paused or this app is excluded.")
        generation = self.app.privacy_generation

        def blocked():
            return (self.app.capture_paused() or generation != self.app.privacy_generation
                    or excluded_window(window_context(hwnd), self.app.excluded_apps))

        def preview(image):
            if image is None or blocked():
                return
            self.app.pocket()
            pet = self.app.mini
            pet.dock.reveal()
            pet.quick_chat(write=True)
            self.attach(pet.panel, image, "Window")

        def failed(_):
            if blocked():
                return
            self.app.pocket()
            self.app.mini.quick_chat(write=True)
            self.app.pocket_message.set("Couldn’t capture this window. Use + → Point at my screen to select an area.")

        self.app.task("Capturing window", lambda: None if blocked() else grab(), preview, failed)

    def attach(self, panel, image, label):
        self.region_version += 1
        self.region = image
        self.app.pocket_message.set(label + " attached for one question. Send to ask, or choose + to save.")
        if not self.app.pocket_draft.get():
            self.app.pocket_draft.set("What am I looking at?")
        panel.render()
        panel.entry.focus_force()
        panel.entry.selection_range(0, "end")

    def select(self, panel, circle=False, explain=False):
        if self.app.j.get("screen_help") == "off":
            return self.app.pocket_message.set("Screen help is off. Enable it in Set up Pip.")
        from devices import visible_exclusion
        if self.app.capture_paused() or visible_exclusion(self.app.excluded_apps):
            return self.app.pocket_message.set("Capture is paused or an excluded window is visible.")
        generation = self.app.privacy_generation
        if self.selecting:
            return
        try:
            from screen_region import select_region
        except ImportError:
            self.app.pocket_message.set(
                "Install requirements-desktop.txt to select a region."
            )
            return
        self.selecting = True
        self.app.pause_wake()
        panel.withdraw()
        panel.pet.withdraw()

        def restore(image):
            self.selecting = False
            self.cancel_selection = None
            panel.pet.deiconify()
            panel.show()
            panel.write()
            if image is not None and generation == self.app.privacy_generation and not self.app.capture_paused():
                if explain:
                    # Keep the user's unsent draft intact. Only the new crop belongs to this turn.
                    self.region_version += 1
                    self.region = image
                    panel.layout()
                    self.app.ask_model("Explain what I circled on my screen.", notify=self.app.pocket_message.set,
                                       crop_only=True)
                    panel.layout()
                else:
                    self.attach(panel, image, "Selection")

        def begin():
            try:
                if (self.app.capture_paused() or self.app.privacy_generation != generation
                        or visible_exclusion(self.app.excluded_apps)):
                    restore(None)
                    self.app.pocket_message.set("Screen selection cancelled by capture settings.")
                    return
                self.cancel_selection = select_region(self.app.root, restore, circle=circle)
            except Exception as error:
                restore(None)
                self.app.pocket_message.set(str(error))

        timer = self.app.root.after(180, begin)
        def cancel_pending():
            self.app.root.after_cancel(timer)
            restore(None)
        self.cancel_selection = cancel_pending

    def clear_screen_capture(self):
        if self.cancel_selection:
            self.cancel_selection()
        self.drop_region()
        if self.app.mini and self.app.mini.panel and self.app.mini.panel.visible:
            self.app.mini.panel.render()

    def read_region(self, notify):
        from saved_items import windows_capture

        image = self.region
        if image is None:
            notify("Select an area first.")
            return

        def work():
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "crop.png"
                image.save(path)
                return (
                    windows_capture("OCR", path)
                    or "No readable text in this selection."
                )

        notify("Reading selection on this laptop…")
        self.app.task("Reading selection", work, notify, notify)

    def save_region(self, reason=None):
        if self.region is None:
            return self.app.pocket_message.set("Select an area first.")
        if reason is None:
            reason = simpledialog.askstring(
                "Save selection", "Why keep this?", parent=self.app.mini.panel
            )
        if reason is None:
            return
        image, project = self.region, self.app.j.get("project")

        def work():
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "Screen selection.png"
                image.save(path)
                return self.app.library.file(path, reason, project)

        def done(ident):
            self.app.saved.refresh(ident)
            self.app.refresh_save_hint()
            self.app.pocket_message.set(
                "Saved your selection" + (" · " + reason if reason else ".")
            )

        self.app.task("Saving selection", work, done, self.app.pocket_message.set)

    def drop_region(self):
        self.region_version += 1
        self.region = None

    def forget_region(self):
        self.drop_region()
        self.app.pocket_message.set("Selection cleared.")

    def open_original(self):
        if not self.matches:
            return self.app.pocket_message.set("Find a saved item first.")
        try:
            self.open_item(self.matches[0], self.app.pocket_message.set)
        except (OSError, ValueError) as error:
            self.app.pocket_message.set(str(error))

    def open_item(self, item, notify):
        if item["kind"] == "Link":
            if not webbrowser.open(item["source"]):
                raise OSError("The browser could not open this link.")
        elif item["kind"] == "Note":
            notify(item["source"])
            return
        else:
            path = self.app.library.media / item["source"]
            if not path.is_file():
                raise ValueError("The saved original is missing from this library.")
            open_item(path)
        notify("Opened " + item["title"] + ".")

    def report_search(self, items):
        self.matches = items
        self.shown_match = items[0] if items else None
        if not items:
            return "No matching saves."
        return self.app.library.describe(items[0], 350) + '\n\nSay “open this” to see the original.'

    def handle(self, words, notify):
        shown = self.shown_match
        self.shown_match = None
        utterance = words.casefold().strip(" ?!.,")
        if self.pending_folder is not None:
            from macos.open_targets import answer_folder
            if answer_folder(self.app, words, notify):
                return True
        if re.fullmatch(r"(?:(?:hey )?pip[, ]+)?(?:(?:can|could|would) you )?(?:please )?open "
                        r"(?:it|this|that)(?: (?:one|thing|item|save|link|screenshot))?(?:,? please)?", utterance):
            selected = self.app.saved.selected() if self.app.saved.frame.winfo_viewable() else None
            item = None if self.region is not None else (shown or selected)
            ident = item["id"] if item else None
            if sys.platform == "darwin" and not ident and self.region is None and self.app.save_hint.winfo_viewable():
                ident = self.app.hint_id
            if ident:
                with self.app.library.connection() as db:
                    item = db.execute("SELECT * FROM saves WHERE id=?", (ident,)).fetchone()
            if item:
                self.awaiting_open_name = False
                try:
                    self.open_item(item, notify)
                except (OSError, ValueError) as error:
                    notify(str(error))
            else:
                self.awaiting_open_name = True
                notify("What would you like me to open?")
            return True
        if self.awaiting_open_name:
            self.awaiting_open_name = False
            if utterance in ("cancel", "never mind", "nevermind"):
                notify("Okay.")
                return True
            from windows_actions import open_command
            reply = open_command(words)
            if not words.startswith("/") and not re.match(r"^(open|launch|start|find|show|check|is|what|why|how|save|stop|finish|resume|switch)\b", reply, re.I):
                if sys.platform == "darwin":
                    from macos.open_targets import named_save
                    item = named_save(self.app, reply)
                    if item:
                        if self.region is not None:
                            self.drop_region()
                        try:
                            self.open_item(item, notify)
                        except (OSError, ValueError) as error:
                            notify(str(error))
                        return True
                words = "Open " + words
            if self.region is not None and re.match(r"^(open|launch|start)\s", words, re.I):
                self.drop_region()
        if self.region is None and words.casefold().strip(" .?!").replace("’", "'") in (
            "today's save", "show today's save", "show me today's save", "revisit a save",
        ):
            from datetime import date
            day = None if words.casefold().strip(" .?!") == "revisit a save" else date.today().isoformat()
            item = self.app.library.revisit(self.app.j.get("project"), day=day)
            notify(self.report_search([item] if item else []))
            return True
        if words.casefold() in (
            "/tools",
            "/sessions",
            "manage my sessions",
            "open my connectors",
        ):
            self.app.open_workspace_tools()
            notify("Tools and sessions opened.")
            return True
        if self.region is None or re.match(r"^(?:(?:hey )?pip[, ]+)?(?:(?:can|could|would) you )?"
                                           r"(?:please )?(?:open|launch)\b", words, re.I):
            from windows_actions import workspace_request
            try:
                if workspace_request(self.app, words, notify):
                    return True
            except (OSError, ValueError) as error:
                notify(str(error))
                return True
        from conversation import checkpoint_reply, chat_capture, greeting
        hello = greeting(words)
        if hello:
            self.drop_region()
            notify(hello)
            return True
        answer = checkpoint_reply(words, self.app.j.get("project"), self.app.j.get("next"))
        if answer:
            notify(answer)
            return True
        capture = chat_capture(words)
        if capture:
            try:
                ident = self.app.library.message(capture, self.app.j.get("project"))
            except ValueError as error:
                notify(str(error))
                return True
            self.app.saved.captured(ident, "")
            notify("Saved that link in Pip.")
            return True
        pref = PREF.match(words)
        if pref:
            value = pref.group(1).strip().rstrip(".")
            self.app.j.add("Preference", value)
            notify("I’ll remember that you prefer " + value + ".")
            return True
        if self.region is not None and words.casefold().strip(" ?.") in (
            "/read",
            "read this",
            "read this text",
            "what does this say",
            "read the text",
        ):
            self.read_region(notify)
            return True
        if self.region is not None and re.match(
            r"^(save|remember|keep) (this|that)\b", words, re.I
        ):
            self.save_region(words)
            return True
        match = RECALL.match(words)
        if not match or (
            words.lower().startswith("what is")
            and not re.search("sav|lik|kept", words, re.I)
        ):
            return False
        if self.region is None and self.routes_locally() and not words.startswith("/"):
            from local_routing import explicit_search
            # A broad prefix like "find" or "what was the" can introduce a new question.
            if not explicit_search(words):
                return False
        query=words[match.end():].strip(" ?.")
        if self.app.j.get("semantic_enabled")=="on":
            self.app.task("Searching saved items",lambda:self.app.library.search(query,limit=4,semantic=True),
                          lambda items: notify(self.report_search(items)),notify)
            return True
        items = self.app.library.search(query)
        if (
            items
            or words.startswith("/find ")
            or re.search(r"\b(save[ds]?|liked|kept|mount I)\b", words, re.I)
        ):
            notify(self.report_search(items))
            return True
        self.matches = []
        return False
