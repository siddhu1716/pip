"""The small write/voice launcher attached to the floating pet."""
import math
import tkinter as tk
from tkinter import font as tkfont
from face import MASK

SURFACE = "#1c302b"
EDGE = "#38574b"
TEXT = "#f4f8f4"
MUTED = "#b8cbc1"
ACCENT = "#beebbc"


class IconButton(tk.Canvas):
    def __init__(self, master, icon, command):
        super().__init__(master,width=30,height=28,bg=SURFACE,bd=0,highlightthickness=0,
                         takefocus=True,cursor="hand2")
        self.command=command
        self.accessibility_label = {"voice": "Talk", "write": "Write", "add": "More actions", "send": "Send"}.get(icon, icon)
        self.icon=icon
        self.bind("<ButtonRelease-1>",lambda _:self.invoke())
        self.bind("<Return>",lambda _:self.invoke())
        self.bind("<space>",lambda _:self.invoke())
        self.bind("<Enter>",lambda _:self.paint(True))
        self.bind("<Leave>",lambda _:self.paint(self.focus_get() is self))
        self.bind("<FocusIn>",lambda _:self.paint(True))
        self.bind("<FocusOut>",lambda _:self.paint(False))
        self.paint(False)

    def invoke(self):
        self.command()
        return "break"

    def paint(self,active):
        self.delete("all")
        color=TEXT
        if self.icon=="send":
            self.create_oval(2,1,28,27,fill=ACCENT,outline="")
            color="#162135"
        elif active:
            self.create_oval(2,1,28,27,fill=EDGE,outline="")
        if self.icon=="voice":
            for x,half in ((6,2),(10,5),(14,9),(18,6),(22,3)):
                self.create_line(x,14-half,x,14+half,width=2,fill=color,capstyle="round")
        elif self.icon=="write":
            if self.tk.call("tk", "windowingsystem") == "aqua":
                self.create_line(9,20,11,14,20,5,24,9,15,18,9,20,fill=color,width=2)
            else:
                self.create_text(15,14,text="\ue70f",font=("Segoe MDL2 Assets",12),fill=color)
        elif self.icon=="add":
            self.create_line(8,14,22,14,width=2,fill=color)
            self.create_line(15,7,15,21,width=2,fill=color)
        elif self.icon=="send":
            self.create_line(15,20,15,8,width=2,fill=color)
            self.create_line(9,14,15,8,21,14,width=2,fill=color,joinstyle="round")


class PocketChat(tk.Toplevel):
    def __init__(self, pet):
        super().__init__(pet)
        self.withdraw()
        self.pet, self.app = pet, pet.app
        self.title("Pip quick chat")
        self.overrideredirect(True)
        from face import make_floating
        make_floating(self)
        self.configure(bg=MASK)
        self.canvas=tk.Canvas(self,bg=MASK,highlightthickness=0,bd=0)
        self.canvas.pack(fill="both",expand=True)
        self.controls=tk.Frame(self.canvas,bg=SURFACE)
        self.focus_card = tk.Frame(self.canvas, bg=SURFACE)
        self.clock = tk.StringVar(self)
        self.focus_heading = tk.Label(self.focus_card, bg=SURFACE, fg=ACCENT, anchor="w",
                                     font=("Segoe UI Semibold", 10))
        self.focus_heading.pack(fill="x")
        tk.Label(self.focus_card, textvariable=self.clock, bg=SURFACE, fg=TEXT, anchor="w",
                 font=("Segoe UI Semibold", 24)).pack(fill="x")
        self.focus_context = tk.Label(self.focus_card, bg=SURFACE, fg=MUTED, anchor="w",
                                     justify="left", font=("Segoe UI", 10))
        self.focus_context.pack(fill="x")
        self.card_window = self.canvas.create_window(17, 10, anchor="nw", window=self.focus_card, state="hidden")
        self.menu=tk.Menu(self,tearoff=False,bg=SURFACE,fg=TEXT,activebackground=EDGE,activeforeground=TEXT)
        self.menu.add_command(label="Save clipboard link or screenshot",
                              command=lambda:self.app.saved.paste(self.app.pocket_message.set))
        self.menu.add_command(label="Point at my screen…",command=lambda:self.app.actions.select(self))
        self.menu.add_command(label="Circle something…",command=lambda:self.app.actions.select(self, circle=True))
        self.menu.add_command(label="Circle and explain…", command=lambda: self.after_idle(self.app.explain_circle))
        self.menu.add_command(label="Read text in selection",command=lambda:self.app.actions.read_region(self.app.pocket_message.set))
        self.menu.add_command(label="Remember selected area…",command=self.app.actions.save_region)
        self.menu.add_command(label="Clear selected area",command=self.app.actions.forget_region)
        self.menu.add_command(label="Open found original",command=self.app.actions.open_original)
        self.menu.add_command(label="Today's save", command=lambda: self.app.actions.handle("Today's save", self.app.pocket_message.set))
        self.menu.add_command(label="Desktop action examples", command=self.show_actions)
        self.app.actions.provider_menu(self.menu)
        self.menu.add_command(label="Tools and sessions…",command=lambda:self.app.open_workspace_tools())
        if self.tk.call("tk", "windowingsystem") == "aqua":
            from macos.launch import copy_checkpoint
            self.menu.add_command(label="Copy checkpoint for iPhone", command=lambda:copy_checkpoint(self.app))
        self.menu.add_command(label="Open full desk",command=lambda:self.app.open_tab(self.app.desk))
        self.message=tk.Text(self.canvas,width=1,height=1,wrap="word",font=("Segoe UI",10),
                             fg=TEXT,bg=SURFACE,selectbackground="#40567b",relief="flat",
                             highlightthickness=0,bd=0,padx=0,pady=0,cursor="arrow",state="disabled")
        self.message_window=self.canvas.create_window(15,7,anchor="nw",window=self.message,state="hidden")
        self.preview_window=self.canvas.create_image(12,7,anchor="nw",state="hidden")
        self.controls_window=self.canvas.create_window(0,0,window=self.controls)
        self.mode="tools"
        self.listening=False
        self.visible=False
        self.entry=None
        self.message_trace=self.app.pocket_message.trace_add("write",self.feedback)
        self.draft_trace=self.app.pocket_draft.trace_add("write",self.update_hint)
        self.bind("<Escape>",self.dismiss)
        self.protocol("WM_DELETE_WINDOW",self.dismiss)

    def action(self, symbol, command, *, accent=False):
        if symbol in ("write","voice","send","add"):
            button=IconButton(self.controls,symbol,command)
            button.pack(side="left")
            return button
        button=tk.Button(self.controls,text=symbol,command=command,
                         font=("Segoe UI Semibold",10),
                         fg=ACCENT if accent else TEXT,bg=SURFACE,activebackground=EDGE,
                         activeforeground=TEXT,highlightthickness=1,highlightcolor=ACCENT,highlightbackground=SURFACE,borderwidth=0,relief="flat",
                         padx=7,pady=0,cursor="hand2",takefocus=True)
        button.pack(side="left",fill="y")
        button.bind("<Return>",lambda _: button.invoke())
        return button

    def show(self):
        self.visible=True
        self.render()
        self.deiconify()
        self.lift()
        self.controls.winfo_children()[0].focus_force()

    def dismiss(self,_event=None):
        if self.app.awaiting_voice:
            self.app.pause_wake()
        if self.listening and self.app.rec.active:
            try:
                self.app.rec.cancel()
            except Exception as error:
                self.app.pocket_message.set(str(error))
                return "break"
            self.app.mic_mode=""
            self.app.aloud_button.config(text="Ask aloud")
            self.app.record_flag.config(text="")
            self.app.pocket_message.set("Recording cancelled.")
        self.listening=False
        self.visible=False
        self.app.actions.drop_region()
        self.mode="tools"
        self.withdraw()
        return "break"

    def write(self):
        self.mode="write"
        self.render()
        self.entry.focus_force()

    def focus_view(self):
        self.mode = "focus"
        app = self.app
        self.focus_heading.configure(text=app.j.get("project") or "Desk focus")
        self.focus_context.configure(text=app.j.get("next") or "Pick one thing to work on.")
        self.update_clock()
        self.render()
        self.controls.winfo_children()[0].focus_set()

    def update_clock(self):
        if self.app.focus_deadline:
            minutes, seconds = divmod(self.app.focus_remaining(), 60)
            value = f"{minutes:02}:{seconds:02}"
        elif self.app.active:
            value = "Focusing"
        else:
            value = "Session finished" if self.app.focus_just_finished else "Time to focus"
        if value != self.clock.get():
            self.clock.set(value)

    def tools_view(self):
        self.mode = "tools"
        self.render()
        self.controls.winfo_children()[0].focus_set()

    def voice(self):
        if not self.listening and self.app.rec.active:
            self.mode="write"
            self.app.pocket_message.set("Finish the current recording first.")
            return
        self.mode="voice"
        self.app.record_question(aloud=True, notify=self.app.pocket_message.set)
        self.listening=self.app.mic_mode=="ask" and bool(self.app.rec.active)
        if not self.listening:
            self.mode="write"
        self.render()

    def submit(self,_event=None):
        words=self.app.pocket_draft.get().strip()
        if words and self.app.submit_question(words,compact=True):
            self.app.pocket_draft.set("")
        return "break"

    def show_actions(self):
        from windows_actions import EXAMPLES
        self.app.pocket_message.set(EXAMPLES)
        self.write()

    def add(self):
        try:
            self.menu.tk_popup(self.controls.winfo_rootx(),self.controls.winfo_rooty()+35)
        finally:
            self.menu.grab_release()

    def update_hint(self,*_):
        if self.entry and self.entry.winfo_exists():
            if self.app.pocket_draft.get():
                self.hint.place_forget()
            else:
                self.hint.place(x=1,rely=.5,anchor="w")

    def feedback(self,*_):
        if self.visible and self.mode in ("write", "voice"):
            self.layout()

    def render(self):
        self.entry=None
        for widget in self.controls.winfo_children():
            widget.destroy()
        if self.mode=="tools":
            self.action("Ask",self.write,accent=True)
            self.action("Talk",self.voice)
            self.action("Circle",self.app.explain_circle)
            self.action("Focus",self.focus_view)
        elif self.mode=="focus":
            if self.app.active:
                self.action("Finish focus", lambda: self.app.set_focus(False, "Sprout"), accent=True)
            else:
                for minutes in (25, 50):
                    self.action(f"{minutes} min", lambda m=minutes: self.app.set_focus(True, "Sprout", m), accent=minutes==25)
            self.action("Back", self.tools_view)
        elif self.mode=="voice":
            self.action("■   Stop & ask",self.voice,accent=True)
            self.action("Cancel",self.dismiss)
        else:
            self.action("add",self.add)
            self.entry=tk.Entry(self.controls,textvariable=self.app.pocket_draft,font=("Segoe UI",11),
                                bg=SURFACE,fg=TEXT,insertbackground=TEXT,relief="flat",
                                highlightthickness=0,bd=0,width=4)
            self.entry.pack(side="left",fill="both",expand=True,padx=(4,6))
            self.entry.bind("<Return>",self.submit)
            self.hint=tk.Label(self.entry,text="Ask Pip…",font=("Segoe UI",11),bg=SURFACE,fg=MUTED,bd=0)
            self.hint.bind("<Button-1>",lambda _:self.entry.focus_set())
            self.update_hint()
            self.action("voice",self.voice)
            self.action("send",self.submit)
        self.layout()

    def layout(self):
        text=self.app.pocket_message.get() if self.mode in ("write", "voice") else ""
        area=self.pet.work_bounds()
        controls_width = self.controls.winfo_reqwidth()
        if self.mode != "write":
            self.controls.update_idletasks()
            controls_width = self.controls.winfo_reqwidth()
        width=min(max({"tools":206,"focus":294,"voice":205,"write":340}[self.mode], controls_width+24),area.right-area.left)
        bar_height=max(44, self.controls.winfo_reqheight()+12)
        reply_height=0
        self.canvas.delete("bubble")
        if text:
            # Cap the reply height; the native Text widget scrolls longer answers.
            self.message.configure(state="normal")
            self.message.delete("1.0","end")
            self.message.insert("1.0",text)
            self.message.configure(state="disabled")
            font=tkfont.Font(font=self.message["font"])
            usable=max(1,width-30)
            self.canvas.itemconfigure(self.message_window,width=usable,state="normal")
            self.message.update_idletasks()
            measured=self.message.count("1.0","end","displaylines")
            lines=measured[0] if measured else 1
            reply_height=min(7,max(1,lines))*font.metrics("linespace")+18
            self.bubble(0,0,width-1,reply_height,14)
            self.canvas.itemconfigure(self.message_window,width=width-30,height=reply_height-14,state="normal")
            self.message.yview_moveto(0)
            reply_height+=5
        else:
            self.canvas.itemconfigure(self.message_window,state="hidden")
        crop=self.app.actions.region if self.mode=="write" else None
        preview_h=0
        if crop is not None:
            from PIL import ImageTk
            thumb=crop.copy()
            thumb.thumbnail((width-24,84))
            self.thumb=ImageTk.PhotoImage(thumb,master=self)
            self.canvas.itemconfigure(self.preview_window,image=self.thumb,state="normal")
            preview_h=thumb.height+14
            self.bubble(0,reply_height,width-1,reply_height+preview_h,12)
            self.canvas.coords(self.preview_window,(width-thumb.width)//2,reply_height+6)
            self.canvas.tag_raise(self.preview_window)
        else:
            self.canvas.itemconfigure(self.preview_window,image="",state="hidden")
            self.thumb = None
        reply_height+=preview_h
        if self.mode == "focus":
            self.focus_context.configure(wraplength=width-34)
            self.canvas.itemconfigure(self.card_window, width=width-34, state="normal")
            self.focus_card.update_idletasks()
            card_height = min(self.focus_card.winfo_reqheight(), max(84, area.bottom-area.top-bar_height-28))
            self.canvas.itemconfigure(self.card_window, height=card_height)
            reply_height = card_height+16
            self.bubble(0, 0, width-1, reply_height+bar_height-1, 18)
        else:
            self.canvas.itemconfigure(self.card_window,state="hidden")
        self.height=reply_height+bar_height
        self.width=width
        if self.mode != "focus":
            self.bubble(0,reply_height,width-1,self.height-1,bar_height//2)
        self.canvas.coords(self.controls_window,width/2,reply_height+bar_height/2)
        self.canvas.itemconfigure(self.controls_window,width=min(controls_width,width-16) if self.mode!="write" else width-22,
                                  height=bar_height-12)
        self.canvas.tag_lower("bubble")
        self.reposition()

    def bubble(self,x1,y1,x2,y2,r):
        r=min(r,(x2-x1)/2,(y2-y1)/2)
        coords=[]
        for cx,cy,start in ((x2-r,y1+r,-90),(x2-r,y2-r,0),(x1+r,y2-r,90),(x1+r,y1+r,180)):
            for step in range(10):
                angle=math.radians(start+step*10)
                coords.extend((cx+r*math.cos(angle),cy+r*math.sin(angle)))
        self.canvas.create_polygon(coords,fill=SURFACE,outline=EDGE,tags="bubble")

    def reposition(self):
        if not self.visible:
            return
        area=self.pet.work_bounds()
        x=self.pet.x+(self.pet.size-self.width)//2
        below=self.pet.y+self.pet.size
        y=below if below+self.height<=area.bottom else self.pet.y-self.height
        x=max(area.left,min(x,area.right-self.width))
        y=max(area.top,min(y,area.bottom-self.height))
        self.geometry(f"{self.width}x{self.height}+{x}+{y}")

    def destroy(self):
        self.thumb = None
        self.app.actions.drop_region()
        if self.listening:
            self.dismiss()
        self.app.pocket_message.trace_remove("write",self.message_trace)
        self.app.pocket_draft.trace_remove("write",self.draft_trace)
        super().destroy()
