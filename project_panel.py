"""Project resumption and the optional detailed checkpoint editor."""
import tkinter as tk
from tkinter import ttk


DETAILS = (("goal","Goal"), ("state","Current state"), ("blocker","Blocker"), ("resources","Files or links"))


def checkpoint_card(rows):
    if not rows:
        return "Save a project and next step to create a checkpoint."
    recent = rows[0]
    lines = [recent["project"] + " · " + recent["created_at"][:16].replace("T"," ")]
    lines.extend(label + ": " + recent[key] for key,label in DETAILS if recent[key])
    lines.append("Next: " + recent["next_step"])
    if len(rows) > 1:
        changed = [label.lower() for key,label in (*DETAILS,("next_step","Next step")) if recent[key] != rows[1][key]]
        if changed:
            lines.append("Changed since last checkpoint: " + ", ".join(changed))
    return "\n".join(lines)


class ProjectPanel(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Project checkpoints")
        self.geometry("510x540")
        content = ttk.Frame(self,padding=14)
        content.pack(fill="both",expand=True)
        ttk.Label(content,text="Resume a project").pack(anchor="w")
        projects = app.j.projects()
        self.project = ttk.Combobox(content,values=projects)
        self.project.accessibility_label = "Choose a project to resume"
        self.project.pack(fill="x")
        self.project.set(app.project.get() or app.j.get("project"))
        self.project.bind("<<ComboboxSelected>>",lambda _:self.load())
        self.project.bind("<Return>",lambda _:self.load())
        self.fields = {}
        for key,label in (*DETAILS,("next_step","Next action")):
            ttk.Label(content,text=label).pack(anchor="w",pady=(3,0))
            self.fields[key]=ttk.Entry(content)
            self.fields[key].accessibility_label = label
            self.fields[key].pack(fill="x")
        buttons=ttk.Frame(content);buttons.pack(fill="x",pady=6)
        ttk.Button(buttons,text="Save checkpoint",command=self.save).pack(side="left")
        ttk.Button(buttons,text="Resume project",command=self.resume).pack(side="left",padx=4)
        self.summary=tk.StringVar(self)
        ttk.Label(content,textvariable=self.summary,wraplength=460,justify="left").pack(anchor="w")
        self.load()

    def load(self):
        name=self.project.get().strip()
        rows=self.app.j.checkpoints(name)
        for key,field in self.fields.items():
            field.delete(0,"end")
            if rows: field.insert(0,rows[0][key])
        self.summary.set(checkpoint_card(rows))

    def save(self):
        values={k:v.get().strip() for k,v in self.fields.items()}
        name=self.project.get().strip()
        try:self.app.j.checkpoint(name,values.pop("next_step"),**values)
        except ValueError as err:
            self.summary.set(str(err));return
        self.project.configure(values=self.app.j.projects())
        self.app.load_project(name)
        self.load()

    def resume(self):
        try:self.app.load_project(self.project.get().strip())
        except ValueError as err:
            self.summary.set(str(err));return
        self.load()
