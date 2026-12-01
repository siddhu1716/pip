"""Pip's local Inbox tab, chat replies and morning delivery."""

from datetime import datetime
import os
import re
import time
import tkinter as tk
from tkinter import ttk, filedialog
import webbrowser

from mail_brief import Briefings, connect, credentials_path, render, source_url


def due(now, clock, previous):
    return now.strftime("%H:%M") >= clock and previous != now.date().isoformat()


class InboxView:
    def __init__(self, app, parent):
        self.app = app
        self.store = Briefings(app.library)
        self.next_check = 0
        self.retry_at = 0
        self.enabled = tk.BooleanVar(parent, value=app.j.get("mail_daily") == "on")
        self.clock = tk.StringVar(parent, value=app.j.get("mail_hour") or "08:00")
        self.mode = tk.StringVar(parent, value="brief")
        self.status = tk.StringVar(parent)
        self.data = self.store.read()
        bar = ttk.Frame(parent)
        bar.pack(fill="x", pady=8)
        ttk.Button(bar, text="Connect Gmail", command=self.authorize).pack(side="left")
        ttk.Button(bar, text="Refresh now", command=self.refresh).pack(
            side="left", padx=6
        )
        ttk.Label(bar, textvariable=self.status, wraplength=420).pack(
            side="left", padx=6
        )
        schedule = ttk.Frame(parent)
        schedule.pack(fill="x", pady=4)
        ttk.Checkbutton(
            schedule,
            text="Morning briefing at",
            variable=self.enabled,
            command=self.schedule,
        ).pack(side="left")
        ttk.Entry(schedule, width=7, textvariable=self.clock).pack(side="left")
        ttk.Button(schedule, text="Save time", command=self.schedule).pack(
            side="left", padx=6
        )
        ttk.Label(schedule, text="Laptop local time · catches up when Pip opens").pack(
            side="left"
        )
        modes = ttk.Frame(parent)
        modes.pack(fill="x", pady=5)
        for title, key in (
            ("Last 24 hours", "brief"),
            ("Applications", "applications"),
        ):
            ttk.Radiobutton(
                modes, text=title, value=key, variable=self.mode, command=self.display
            ).pack(side="left", padx=3)
        self.summary = tk.StringVar(parent)
        ttk.Label(
            parent, textvariable=self.summary, wraplength=690, justify="left"
        ).pack(anchor="w", pady=3)
        self.rows = ttk.Treeview(
            parent, columns=("label", "subject"), show="headings", height=6
        )
        self.rows.heading("label", text="From / update")
        self.rows.heading("subject", text="Subject")
        self.rows.column("label", width=150, stretch=False)
        self.rows.pack(fill="both", expand=True, pady=4)
        self.rows.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        self.rows.bind("<Double-1>", lambda _: self.open_source())
        self.detail = tk.StringVar(parent)
        ttk.Label(
            parent, textvariable=self.detail, wraplength=680, justify="left"
        ).pack(anchor="w", pady=5)
        ttk.Button(
            parent, text="Open original in Gmail", command=self.open_source
        ).pack(anchor="w")
        self.display()

    def schedule(self):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", self.clock.get().strip()):
            self.enabled.set(self.app.j.get("mail_daily") == "on")
            self.status.set("Enter a 24-hour time such as 08:00.")
            return
        self.app.j.set("mail_hour", self.clock.get().strip())
        self.app.j.set("mail_daily", "on" if self.enabled.get() else "off")
        self.next_check = self.retry_at = 0
        self.status.set(
            "Daily briefing at " + self.clock.get() + "."
            if self.enabled.get()
            else "Daily briefing paused."
        )

    def authorize(self):
        path = None
        if not os.getenv("PIP_GOOGLE_CLIENT_ID"):
            path = filedialog.askopenfilename(
                parent=self.app.root,
                title="Choose Google's Desktop app OAuth client JSON",
                filetypes=[("Google client JSON", "*.json")],
            )
            if not path:
                self.status.set(
                    "Use a Google Desktop app OAuth client JSON. Setup is in the Inbox section of the desktop guide."
                )
                return
        self.status.set("Waiting for Google sign-in…")

        def ready(_):
            self.enabled.set(True)
            self.schedule()
            self.refresh()

        self.app.task(
            "Connecting Gmail",
            lambda: connect(self.app.j.home, path),
            ready,
            self.status.set,
        )

    def ask(self, mode, notify):
        self.mode.set(mode)
        self.refresh(notify=notify)

    def refresh(self, notify=None, morning=False):
        requested_mode = self.mode.get()
        if "Inbox refresh" in self.app.busy:
            if notify:
                notify("Pip is already refreshing your inbox.")
            return
        if not (
            credentials_path(self.app.j.home).is_file() or os.getenv("PIP_GMAIL_TOKEN")
        ):
            message = "Open Pip’s desk → Inbox → Connect Gmail to get live briefings."
            self.status.set(message)
            if notify:
                notify(message)
            return
        self.status.set("Checking Gmail…")
        if notify:
            notify("Checking Gmail…")

        def done(data):
            self.data = data
            self.display()
            if notify:
                notify(render(data, requested_mode))
            if morning:
                self.app.j.set(
                    "mail_last_day",
                    datetime.fromisoformat(data["asof"]).date().isoformat(),
                )
                self.toast()

        def failed(error):
            self.retry_at = time.monotonic() + 900
            self.status.set(str(error))
            if notify:
                notify(
                    str(error)
                    + (
                        "\n\nLast successful check\n"
                        + render(self.data, requested_mode)
                        if self.data
                        else ""
                    )
                )

        self.app.task(
            "Inbox refresh", lambda: self.store.refresh(self.app.j.home), done, failed
        )

    def tick(self):
        now = time.monotonic()
        if now < self.next_check:
            return
        self.next_check = now + 30
        if (
            self.enabled.get()
            and now >= self.retry_at
            and due(
                datetime.now(),
                self.app.j.get("mail_hour") or "08:00",
                self.app.j.get("mail_last_day"),
            )
        ):
            self.refresh(morning=True)

    def toast(self):
        toast = tk.Toplevel(self.app.root)
        toast.withdraw()
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)

        def show():
            toast.destroy()
            self.app.open_tab(self.app.mail_tab)

        ttk.Button(
            toast, text="Your Pip morning briefing is ready", command=show, padding=12
        ).pack()
        toast.update_idletasks()
        w, h = toast.winfo_reqwidth(), toast.winfo_reqheight()
        toast.geometry(
            f"+{max(0, toast.winfo_screenwidth() - w - 24)}+{max(0, toast.winfo_screenheight() - h - 68)}"
        )
        toast.deiconify()
        toast.after(18000, toast.destroy)

    def display(self):
        self.rows.delete(*self.rows.get_children())
        self.shown = {}
        data = self.data
        if not data:
            self.status.set("Connect Gmail for a read-only briefing.")
            self.detail.set(
                "See recent email summaries and confirmed application updates here."
            )
            return
        mode = self.mode.get()
        self.summary.set(
            ("Pip’s summary\n" + data["summary"])
            if mode == "brief" and data.get("summary")
            else ""
        )
        for index, m in enumerate(
            data["updates" if mode == "applications" else "inbox"], 1
        ):
            row = self.rows.insert(
                "",
                "end",
                values=(
                    m["stage"]
                    if mode == "applications"
                    else f"[{index}] {m['sender']}",
                    m["subject"],
                ),
            )
            self.shown[row] = m
        self.status.set(
            data["account"] + " · Last checked " + data["asof"].replace("T", " ")
        )
        if self.shown:
            self.rows.selection_set(next(iter(self.shown)))
        self.show_detail()

    def selected(self):
        return self.shown.get(next(iter(self.rows.selection()), ""))

    def show_detail(self):
        msg = self.selected()
        self.detail.set(
            (
                datetime.fromtimestamp(msg["stamp"]).strftime("%d %b %Y")
                + " · "
                + msg["sender"]
                + "\n"
                + msg["snippet"]
            )
            if msg
            else "No matching messages in this view."
        )

    def open_source(self):
        msg = self.selected()
        if msg:
            webbrowser.open(source_url(self.data["account"], msg["thread"]))
