"""Launch the full shared desktop from Pip.app or directly from a checkout."""
from pathlib import Path
import fcntl
import os
import signal
import subprocess
import sys
import threading
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def copy_checkpoint(app):
    project, step = app.j.get("project"), app.j.get("next")
    if project and step:
        title = " ".join(project.splitlines())
        app.copy(f"Pip checkpoint\nProject: {title}\nNext step: {step}")
        app.tell("Checkpoint copied for My Pip on iPhone.")
    else:
        app.tell("Save a project checkpoint first.")


class DesktopInstance:
    """Hold one writer per profile and pass repeat launches to its pet."""
    def __init__(self, home):
        home.mkdir(parents=True, exist_ok=True)
        self.lock = (home / "desktop.lock").open("a")
        self.reveal = home / "reveal.request"

    def acquire(self):
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.reveal.touch()
            return False
        return True

    def requested(self):
        try:
            self.reveal.unlink()
        except FileNotFoundError:
            return False
        return True


def main():
    os.chdir(ROOT)
    from memory import default_home
    home = default_home()
    instance = DesktopInstance(home)
    with instance.lock:
        if instance.acquire():
            launch(home, instance)


def launch(home, instance):
    import certifi
    import tkinter as tk
    from tkinter import messagebox
    from buddy import App
    from desktop_paths import data_root
    from macos.migrate import import_preview

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    root = tk.Tk()
    root.withdraw()
    try:
        if "DESKBUDDY_DATA_DIR" not in os.environ:
            import_preview(data_root() / "MacPreview", home)
        app = App(root, home=home, instance=instance)
        menu = tk.Menu(root)
        actions = tk.Menu(menu, tearoff=False)
        for name, callback in (("Show Sprout", app.reveal_pet), ("Open desk", app.keyboard_desk),
                               ("Set up Pip…", app.open_setup), ("Copy checkpoint", lambda: copy_checkpoint(app)), ("Quit Pip", app.close)):
            actions.add_command(label=name, command=callback)
        menu.add_cascade(label="Companion", menu=actions)
        root.configure(menu=menu)
        root.createcommand("::tk::mac::Quit", app.close)
        root.createcommand("::tk::mac::ReopenApplication", app.reveal_pet)
        for signum, action in ((signal.SIGUSR1, app.reveal_pet), (signal.SIGUSR2, app.keyboard_desk),
                               (signal.SIGTERM, app.close)):
            signal.signal(signum, lambda *_, callback=action: root.after_idle(callback))
        if channel := os.getenv("PIP_STATUS_CHANNEL"):
            from Foundation import NSDistributedNotificationCenter
            def update_status(previous=None):
                remaining = app.focus_remaining() if app.active and app.focus_deadline else 0
                minutes = (remaining + 59) // 60
                if previous != minutes:
                    NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_(
                        "PipDesktopStatus", channel, {"minutes": minutes}, True)
                root.after(1000, update_status, minutes)
            update_status()
        if (data_root() / "PipInference/installation.json").is_file():
            subprocess.Popen([sys.executable, str(ROOT / "scripts/setup_local.py"), "--start-installed"])
        from pip_speech import load_voice
        root.after(1800, lambda: threading.Thread(target=load_voice, daemon=True).start())
        app.first_run()
        root.mainloop()
    except Exception as exc:
        traceback.print_exc()
        messagebox.showerror("Pip could not open the desktop", str(exc), parent=root)
        raise


if __name__ == "__main__":
    main()
