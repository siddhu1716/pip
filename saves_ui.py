"""Capture, search and revisit things explicitly shared with the desktop buddy."""
import os
import sys
from desktop_paths import open_item
from pathlib import Path
from queue import Empty, SimpleQueue
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
import webbrowser

from saved_items import SUPPORTED, split_link


class SavesPanel:
    def __init__(self, app, frame, label, field, button, row):
        self.app = app
        self.library = app.library
        self.search_timer = None
        self.search_worker = None
        self.search_status = tk.StringVar(frame)
        self.filter_project = tk.StringVar(frame)
        self.filter_type = tk.StringVar(frame)
        self.filter_origin = tk.StringVar(frame)
        self.filter_since = tk.StringVar(frame)
        self.frame = frame
        self.scanning = False
        self.next_scan = 0
        self.found = {}
        self.inbox_error = ""
        label(frame,"Saved for later",17,bold=True).pack(anchor="w")
        label(frame,"Why keep this? A few words now will help you find it later.").pack(anchor="w")
        self.note = field(frame)
        self.note.accessibility_label = "Why keep this save?"
        bar = row(frame)
        button(bar,"Paste link or screenshot",self.paste,True).pack(side="left")
        button(bar,"Add files…",self.add_files).pack(side="left",padx=5)
        button(bar,"Set iPhone inbox…",self.set_inbox).pack(side="right")
        self.inbox = label(frame,"",9,wrap=700)
        self.inbox.pack(anchor="w")
        self.inbox_status()
        label(frame,"Find a save by words, project or screenshot text").pack(anchor="w",pady=(9,0))
        self.query = field(frame)
        self.query.accessibility_label = "Search saved items"
        self.query.bind("<KeyRelease>",lambda _: self.refresh())
        self.query.bind("<<PipValueChanged>>",lambda _: self.refresh())
        filters = row(frame)
        for name,var,width,options in (
                ("Project",self.filter_project,13,None),
                ("Type",self.filter_type,8,("", "Note","Link","Image","Video","Presentation")),
                ("Source",self.filter_origin,12,("","Pip","Phone","Robot","Telegram","Shared folder","Instagram export")),
                ("Since YYYY-MM-DD",self.filter_since,12,None)):
            ttk.Label(filters,text=name).pack(side="left")
            widget=(ttk.Combobox(filters,textvariable=var,values=options,state="readonly",width=width)
                    if options else ttk.Entry(filters,textvariable=var,width=width))
            widget.pack(side="left",padx=(2,5))
            widget.accessibility_label = name
            widget.bind("<<ComboboxSelected>>" if options else "<KeyRelease>",lambda _:self.refresh())
            if not options:
                widget.bind("<<PipValueChanged>>",lambda _:self.refresh())
        ttk.Label(frame,textvariable=self.search_status).pack(anchor="w")
        self.tree = ttk.Treeview(frame,columns=("kind","title","note"),show="headings",height=4,selectmode="browse")
        self.tree.accessibility_label = "Saved items"
        for key,title,width in (("kind","Type",60),("title","Original",220),("note","Why I saved it",270)):
            self.tree.column(key,width=width,stretch=key!="kind")
            self.tree.heading(key,text=title)
        self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",lambda _: self.details())
        self.tree.bind("<FocusIn>",lambda _: self.focus_first_result())
        self.tree.bind("<Double-1>",lambda _: self.open_original())
        self.tree.bind("<Return>",lambda _: self.open_original())
        self.detail = tk.Text(frame,height=3,wrap="word",font=("Segoe UI",10),bd=0,bg="#f8f6ef",fg="#344d41",
                              state="disabled",takefocus=True,highlightthickness=2,highlightcolor="#225f4e",
                              highlightbackground="#f8f6ef")
        self.detail.accessibility_label = "Selected save details"
        self.detail.accessibility_read_only = True
        from keyboard_navigation import tab_moves_focus
        tab_moves_focus(self.detail)
        self.detail.pack(fill="x",pady=(5,0))
        bar = row(frame)
        button(bar,"Open original",self.open_original).pack(side="left")
        button(bar,"Analyze content",self.analyze).pack(side="left",padx=4)
        button(bar,"Edit reason…",self.edit).pack(side="left",padx=5)
        button(bar,"Revisit a save",self.revisit).pack(side="left")
        controls = tk.Menubutton(bar, text="Memory controls ▾", relief="raised", takefocus=True)
        controls.pack(side="left", padx=5)
        self.memory_menu = tk.Menu(controls, tearoff=False)
        controls.config(menu=self.memory_menu)
        self.memory_menu.add_command(label="Export saved library…", command=self.export_library)
        self.memory_menu.add_command(label="Import saved library…", command=self.import_library)
        self.memory_menu.add_command(label="Delete selected save…", command=self.delete_selected)
        self.memory_menu.add_command(label="Set up local semantic search…", command=lambda:self.setup_model("embedding"))
        self.memory_menu.add_command(label="Set up local intent router…", command=lambda:self.setup_model("router"))
        self.memory_menu.add_command(label="Turn off intent routing", command=lambda:self.app.j.set("router_enabled","off"))
        self.memory_menu.add_command(label="Pause local semantic search", command=self.pause_search)
        self.dictation_choice = tk.StringVar(frame, value=self.app.j.get("dictation_engine") or ("whisper" if sys.platform == "darwin" else "windows"))
        self.dictation_menu = tk.Menu(self.memory_menu, tearoff=False)
        self.memory_menu.add_cascade(label="Dictation engine", menu=self.dictation_menu)
        for value, title in (("apple", "Apple speech · on device") if sys.platform == "darwin" else ("windows", "Windows speech"), ("whisper", "Whisper tiny.en · English")):
            self.dictation_menu.add_radiobutton(label=title, variable=self.dictation_choice,
                                                value=value, command=self.choose_dictation)
        self.link_previews=tk.BooleanVar(self.frame,value=self.app.j.get("public_link_previews")!="off")
        self.memory_menu.add_checkbutton(label="Fetch public link previews",variable=self.link_previews,
            command=lambda:self.app.j.set("public_link_previews","on" if self.link_previews.get() else "off"))
        controls.bind("<Return>", lambda _: self.memory_menu.tk_popup(controls.winfo_rootx(), controls.winfo_rooty()+25))
        self.refresh()

    def export_library(self):
        from memory_archive import export_library
        path = filedialog.asksaveasfilename(parent=self.frame, title="Export saved library",
            defaultextension=".zip", initialfile="Pip saved library.zip", filetypes=[("Pip saved library", "*.zip")])
        if path:
            self.app.task("Exporting saves", lambda: export_library(self.library, path),
                          lambda n: self.app.tell(f"Exported {n} saves with their original media."))

    def import_library(self):
        from memory_archive import restore_library
        path = filedialog.askopenfilename(parent=self.frame, title="Import saved library", filetypes=[("Pip saved library","*.zip")])
        if path:
            def done(result):
                count, repaired = result
                self.refresh()
                self.app.refresh_save_hint()
                message = f"Imported {count} new saves."
                if repaired:
                    message += f" Repaired {repaired} original {'file' if repaired == 1 else 'files'}."
                self.app.tell(message)
            self.app.task("Importing saved library", lambda: restore_library(self.library, path), done)

    def delete_selected(self):
        from memory_archive import delete_save
        item = self.selected()
        if not item:
            return self.app.tell("Select a save to delete.")
        if messagebox.askyesno("Delete this local save?", "Remove the saved copy, its reason and derived text?\n\n"+item["title"],
                               default="no", parent=self.frame):
            def done(_):
                self.refresh()
                self.app.actions.matches = []
                self.app.actions.shown_match = None
                self.app.refresh_save_hint()
                self.app.tell("Deleted the local save.")
            self.app.task("Deleting save", lambda: delete_save(self.library, item["id"]), done)

    def cancel_search(self):
        if self.search_timer is not None:
            self.frame.after_cancel(self.search_timer)
            self.search_timer = None

    def refresh(self, ident=None):
        self.cancel_search()
        q = self.query.get().strip()
        filters = dict(project=self.filter_project.get().strip(),kind=self.filter_type.get(),since=self.filter_since.get().strip(),
                       origin=self.filter_origin.get())
        self.render_results(self.library.search(q, **filters),ident)
        self.search_status.set("")
        if q and self.app.j.get("semantic_enabled")=="on":
            self.search_status.set("Finding related saves…")
            self.search_timer = self.frame.after(60, self.semantic_results, q, filters, ident)

    def semantic_results(self, query, filters, ident):
        if self.search_worker is not None and self.search_worker.is_alive():
            self.search_timer = self.frame.after(20, self.semantic_results, query, filters, ident)
            return
        # A new edit cancels the callback that would display this request's results.
        results = SimpleQueue()
        library = self.library
        def work():
            try:
                from retrieval import available
                active = available()
                rows = library.search(query, semantic=active, **filters)
                status = "Local meaning and keyword search" if active else "Keyword search · semantic model unavailable"
                results.put((rows, status))
            except Exception as error:
                results.put((None, str(error)))
        self.search_worker = threading.Thread(target=work, daemon=True)
        self.search_worker.start()
        self.finish_search(results, ident)

    def finish_search(self, results, ident):
        try:
            rows, status = results.get_nowait()
        except Empty:
            self.search_timer = self.frame.after(20, self.finish_search, results, ident)
            return
        self.search_timer = None
        if rows is not None:
            self.render_results(rows, ident)
        self.search_status.set(status)

    def render_results(self, rows, ident=None):
        selected = self.tree.selection()
        ident = ident or (selected[0] if selected else None)
        self.found = {r["id"]:r for r in rows}
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            self.tree.insert("","end",iid=r["id"],values=(r["kind"],r["title"],r["note"].replace("\n"," ")))
        if ident in self.found:
            self.tree.focus(ident)
            self.tree.selection_set(ident)
            self.tree.see(ident)
        elif self.tree.focus_get() is self.tree:
            self.focus_first_result()
        self.details()

    def focus_first_result(self):
        if self.tree.selection() or not self.found:
            return
        ident = next(iter(self.found))
        self.tree.focus(ident)
        self.tree.selection_set(ident)
        self.tree.see(ident)

    def setup_model(self, role, install=True):
        import subprocess, sys
        size = "61 MB English search models" if role == "embedding" else "639 MB Qwen routing model"
        if install and not messagebox.askyesno("Set up local model?", f"Install the {size} on this laptop?",
                                              parent=self.frame):
            return
        def work():
            args=[sys.executable,str(Path(__file__).parent/"scripts"/"setup_continuity.py"),role]
            if install:args.append("--install")
            subprocess.run(args,
                           check=True,creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        def ready(_):
            if install:self.app.j.set("semantic_enabled" if role=="embedding" else "router_enabled","on")
            self.app.next_embedding=0;self.refresh()
            self.app.tell(f"Local {role} model ready.")
        self.app.task("Preparing local "+role,work,ready)

    def choose_dictation(self):
        from local_dictation import installed
        from scripts.setup_dictation import install

        if self.dictation_choice.get() in ("apple", "windows"):
            self.app.j.set("dictation_engine", self.dictation_choice.get())
            self.app.tell("System speech handles dictation.")
            return
        if not installed() and not messagebox.askyesno(
                "Set up English dictation?", "Download the 104 MB Whisper model for short voice questions?",
                parent=self.frame):
            self.dictation_choice.set(self.app.j.get("dictation_engine") or ("whisper" if sys.platform == "darwin" else "windows"))
            return

        def ready(_):
            if self.dictation_choice.get() == "whisper":
                self.app.j.set("dictation_engine", "whisper")
                self.app.tell("Whisper is ready for English push-to-talk questions up to 30 seconds.")

        def failed(error):
            self.dictation_choice.set(self.app.j.get("dictation_engine") or ("whisper" if sys.platform == "darwin" else "windows"))
            self.app.tell("Whisper setup failed. Choose Whisper to retry. " + error)

        if "Preparing local dictation" not in self.app.busy:
            self.app.task("Preparing local dictation", install, ready, failed)

    def pause_search(self):
        self.app.j.set("semantic_enabled","off")
        self.refresh()
        self.app.tell("Local semantic indexing paused.")

    def selected(self):
        ids = self.tree.selection()
        return self.found.get(ids[0]) if ids else None

    def details(self):
        item = self.selected()
        text = "Select a save to see its details." if self.found else "No saves match." if self.query.get() else "Your first save will appear here."
        if item:
            text = self.library.describe(item)
            if item["kind"] == "Image" and not item["ocr"]:
                text += "\nNo readable text was extracted. You can add a reason to find this image."
        self.detail.config(state="normal")
        self.detail.delete("1.0","end")
        self.detail.insert("1.0",text)
        self.detail.config(state="disabled")

    def captured(self, ident, raw_note):
        if self.note.get() == raw_note:
            self.note.delete(0,"end")
        self.query.delete(0,"end")
        self.show_item(ident)
        self.app.refresh_save_hint()
        self.app.react("happy")
        self.app.tell("Saved in Pip. Double-click it to reopen the original.")

    def show_item(self, ident):
        self.query.delete(0,"end")
        self.refresh(ident)
        if ident not in self.found:
            # A resurfaced item can be older than the 120 recent rows on screen.
            with self.library.connection() as db:
                record = db.execute("SELECT * FROM saves WHERE id=?", (ident,)).fetchone()
            if record:
                item = dict(record)
                self.found[ident] = item
                self.tree.insert("","0",iid=ident,values=(item["kind"],item["title"],item["note"].replace("\n"," ")))
                self.tree.selection_set(ident)
                self.tree.see(ident)
                self.details()

    def paste(self, notify=None):
        note, project = ("" if notify else self.note.get()), self.app.j.get("project")
        def saved(ident):
            self.captured(ident,note)
            if notify: notify("Saved to Pip.")
        try:
            text = self.frame.clipboard_get()
            split_link(text)
        except (ValueError,tk.TclError):
            if notify: notify("Saving screenshot…")
            self.app.task("Saving screenshot", lambda: self.library.clipboard_image(note,project),
                          saved,notify)
            return
        try:
            saved(self.library.link(text,note,project))
        except (ValueError,OSError) as exc:
            self.app.tell(exc)
            if notify: notify(str(exc))

    def add_files(self):
        paths = filedialog.askopenfilenames(parent=self.app.root,title="Send to Pip",filetypes=[
            ("Images, videos, links and Instagram exports"," ".join("*"+s for s in sorted(SUPPORTED | {".json"})))])
        if not paths:
            return
        note, project = self.note.get(), self.app.j.get("project")
        def collect():
            saved, errors = [], []
            for path in paths:
                try:
                    if Path(path).suffix.lower()==".json":
                        ids,skipped=self.library.instagram_export(path)
                        saved.extend(ids)
                        if skipped:
                            errors.append(f"{skipped} export record(s) had no supported link.")
                    else:
                        saved.append(self.library.file(path,note,project))
                except (ValueError,OSError) as exc:
                    errors.append(f"{Path(path).name}: {exc}")
            return saved, errors
        def done(result):
            saved, errors = result
            if saved:
                self.captured(saved[-1],note)
            self.app.tell(f"Saved {len(saved)} item(s)." + (" " + errors[0] if errors else ""))
        self.app.task("Importing files", collect, done)

    def index_next(self):
        if not self.link_previews.get():
            return
        from media_context import analyze
        with self.library.connection() as db:
            row=db.execute("SELECT s.* FROM media_queue q JOIN saves s ON s.id=q.id WHERE q.next_try<=? AND s.kind='Link'"
                           " ORDER BY q.attempts,s.added LIMIT 1",(time.time(),)).fetchone()
        if not row:return
        item=dict(row)
        self.app.indexing=True
        def run():
            try:
                analyze(self.library,item)
            except Exception:
                with self.library.connection() as db:
                    db.execute("UPDATE media_queue SET attempts=attempts+1,next_try=?+min(86400,60*(1<<min(attempts,10))) WHERE id=?",(time.time(),item["id"]))
            finally:self.app.events.put(("indexed","",item["id"]))
        threading.Thread(target=run,daemon=True).start()

    def analyze(self):
        from media_context import analyze
        item=self.selected()
        if not item:return self.app.tell("Select a save first.")
        self.app.task("Analyzing content",lambda:analyze(self.library,item),lambda _:self.show_item(item["id"]))

    def edit(self):
        item = self.selected()
        if not item:
            return self.app.tell("Select a save first.")
        note = simpledialog.askstring("Why keep this?","Words you would use to find this again",
                                      initialvalue=item["note"],parent=self.app.root)
        if note is not None:
            self.library.update_note(item["id"],note)
            self.refresh(item["id"])
            self.app.refresh_save_hint()

    def open_original(self):
        item = self.selected()
        if not item:
            return self.app.tell("Select a save first.")
        try:
            if item["kind"] == "Link":
                url, _ = split_link(item["source"])
                webbrowser.open(url)
            elif item["kind"] == "Note":
                self.app.read_window(item["title"],item["source"])
            else:
                open_item(self.library.media / item["source"])
        except (OSError, ValueError) as exc:
            self.app.tell(exc)

    def revisit(self):
        item = self.library.revisit(self.app.j.get("project"))
        if not item:
            return self.app.tell("Save a link or screenshot first.")
        self.show_item(item["id"])
        self.app.tell("From your current project or the oldest save you haven’t revisited.")

    def set_inbox(self):
        folder = filedialog.askdirectory(parent=self.app.root,title="Choose a dedicated, synced Pip Inbox folder")
        if folder:
            self.app.j.set("saves_inbox",folder)
            self.inbox_error = ""
            self.inbox_status()
            self.next_scan = 0
            self.poll()

    def inbox_status(self):
        folder = self.app.j.get("saves_inbox")
        self.inbox.config(text=self.inbox_error or (f"Watching {folder}" if folder else "iPhone shares can arrive through a synced Pip Inbox folder."))

    def poll(self):
        if self.scanning or time.monotonic() < self.next_scan:
            return
        self.next_scan = time.monotonic()+20
        folder = self.app.j.get("saves_inbox")
        if not folder:
            return
        self.scanning = True
        project = self.app.j.get("project")
        def worker():
            try:
                result = self.library.scan(folder,project)
            except Exception as exc:
                result = ([], [str(exc)])
            self.app.events.put(("saves_inbox",folder,result))
        threading.Thread(target=worker,daemon=True).start()

    def finish_scan(self, folder, result):
        self.scanning = False
        if folder != self.app.j.get("saves_inbox"):
            self.next_scan = 0
            return
        items, errors = result
        self.inbox_error = ("Inbox: " + errors[0]) if errors else ""
        self.inbox_status()
        if items:
            self.refresh()
            self.app.refresh_save_hint()
            self.app.react("happy")
            self.app.tell(f"Received {len(items)} item(s) from your Pip Inbox.")
