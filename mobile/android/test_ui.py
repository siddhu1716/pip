"""Check the installed companion on a disposable emulator and save its rendered screens."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PACKAGE = "app.pip.companion"
ACTIVITY = PACKAGE + "/.PipActivity"
HOW_TO_PAIR = "On your laptop open Pip Desk → Phone inbox → Pair a phone, then scan the code."
OLD_LINK = ("This pairing link is from an older Pip. On your laptop, open Pip Desk, choose Phone inbox, "
            "then Pair a phone, and scan the new code.")


def adb(*args):
    return subprocess.check_output(["adb", *map(str, args)], timeout=30)


def screen(text, widget=None, *, scroll=False):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        adb("shell", "uiautomator", "dump", "/sdcard/pip-interface.xml")
        tree = ET.fromstring(adb("exec-out", "cat", "/sdcard/pip-interface.xml"))
        # A freshly booted emulator can show a system "isn't responding" dialog over Pip.
        busy = next((n for n in tree.iter("node") if n.get("resource-id") == "android:id/aerr_wait"), None)
        if busy is not None:
            tap(busy)
            continue
        for node in tree.iter("node"):
            matches_text = text is None or node.get("text", "").split() == text.split()
            if matches_text and (not widget or node.get("class") == "android.widget." + widget):
                return node
        if scroll:
            match = re.search(rb"(\d+)x(\d+)", adb("shell", "wm", "size"))
            w, h = map(int, match.groups())
            adb("shell", "input", "swipe", w // 2, h * 3 // 4, w // 2, h // 3, 360)
        time.sleep(.25)
    raise AssertionError(f"Cannot find {text!r} in {ET.tostring(tree, encoding='unicode')}")


def tap(node):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    assert x2 > x1 and y2 > y1, node.attrib
    adb("shell", "input", "tap", (x1 + x2) // 2, (y1 + y2) // 2)


def screenshot(folder, name):
    image = adb("exec-out", "screencap", "-p")
    assert image.startswith(b"\x89PNG\r\n\x1a\n"), name
    (folder / name).write_bytes(image)


def start(*args):
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "am", "start", "-W", "-n", ACTIVITY, *args)


class Laptop:
    """Pip Desk's phone receiver, the pip-link command built from crates/pip-link."""

    def __init__(self, home):
        binary = os.environ.get("PIP_LINK") or str(ROOT / "target" / "release" / "pip-link")
        self.process = subprocess.Popen(
            [binary, "--profile", str(home), "--host", "127.0.0.1", "--port", "0"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        ready = json.loads(self.process.stdout.readline() or "{}")
        if not ready.get("ready"):
            self.process.kill()
            raise AssertionError(f"Pip Desk's receiver didn't start: {ready}")
        self.port = urlsplit(ready["url"]).port

    def invite(self, name):
        self.process.stdin.write(json.dumps({"invite": name}) + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())["invite"]

    def stop(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=30)
        finally:
            if self.process.poll() is None:
                self.process.kill()


def verify_paired_share(folder):
    from saved_items import SavedItems

    with tempfile.TemporaryDirectory() as tmp:
        link = Laptop(Path(tmp))
        try:
            invite = dict(parse_qsl(urlsplit(link.invite("Emulator")["link"]).query))
            # The emulator's 10.0.2.2 routes to loopback on the CI host. The pin doesn't depend on the address.
            invite["u"] = f"https://10.0.2.2:{link.port}"
            adb("shell", "am", "force-stop", PACKAGE)
            # Quoted so the device shell keeps the link whole.
            adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW",
                "-d", f"'pip://pair?{urlencode(invite)}'", PACKAGE)
            screen(f"Paired with {invite['n']}.")
            start("-a", "android.intent.action.SEND", "-t", "text/plain",
                  "--es", "android.intent.extra.TEXT", "Training-notes")
            screen("Training-notes", "EditText")
            screen("Your laptop doesn't offer asking questions or desk focus yet.", scroll=True)
            tap(screen("Save to Pip", "Button", scroll=True))
            screen("Saved on your laptop.")
            screenshot(folder, "paired-capture.png")
            with SavedItems(Path(tmp)).connection() as db:
                saved = db.execute("""SELECT s.source FROM saves s JOIN source_event e
                    ON e.artefact=s.id AND e.origin='Phone app'""").fetchall()
            assert [row["source"] for row in saved] == ["Training-notes"], [tuple(row) for row in saved]
        finally:
            link.stop()


def run(apk, folder):
    assert adb("shell", "getprop", "ro.kernel.qemu").strip() == b"1", "Use a disposable Android emulator"
    folder.mkdir(parents=True, exist_ok=True)
    adb("install", "-r", apk)
    adb("shell", "pm", "clear", PACKAGE)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard")
    for mode, scale in [("no", "1.0"), ("yes", "1.3")]:
        adb("shell", "cmd", "uimode", "night", mode)
        adb("shell", "settings", "put", "system", "font_scale", scale)
        start()
        home = screen("My Pip", "Button")
        assert home.get("selected") == "true"
        screen("Pairing link")
        screenshot(folder, f"home-night-{mode}.png")
        tap(screen("Capture & chat", "Button"))
        assert screen("Capture & chat", "Button").get("selected") == "true"
        screen("Send to Pip")
        screenshot(folder, f"capture-night-{mode}.png")
    start("-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", "Training-notes")
    screen("Training-notes", "EditText")
    tap(screen("Save to Pip", "Button", scroll=True))
    screen("Pair your laptop first. " + HOW_TO_PAIR)
    start()
    tap(screen(None, "EditText"))
    adb("shell", "input", "text", "http://10.0.2.2:47632/capture/emulator-test")
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    tap(screen("Pair", "Button", scroll=True))
    screen(OLD_LINK)
    verify_paired_share(folder)
    print("Installed APK passed home, capture, unpaired recovery, old-link refusal, pinned pairing and delivery to Pip Desk.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
