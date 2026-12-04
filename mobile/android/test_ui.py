"""Check the installed companion on a disposable emulator and save its rendered screens."""
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "app.pip.companion"
ACTIVITY = PACKAGE + "/.PipActivity"


def adb(*args):
    return subprocess.check_output(["adb", *map(str, args)], timeout=30)


def screen(text, widget=None, *, scroll=False):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        adb("shell", "uiautomator", "dump", "/sdcard/pip-interface.xml")
        tree = ET.fromstring(adb("exec-out", "cat", "/sdcard/pip-interface.xml"))
        for node in tree.iter("node"):
            if node.get("text") == text and (not widget or node.get("class") == "android.widget." + widget):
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


def run(apk, folder):
    assert adb("shell", "getprop", "ro.kernel.qemu").strip() == b"1", "Use a disposable Android emulator"
    folder.mkdir(parents=True, exist_ok=True)
    adb("install", "-r", apk)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard")
    for mode, scale in [("no", "1.0"), ("yes", "1.3")]:
        adb("shell", "cmd", "uimode", "night", mode)
        adb("shell", "settings", "put", "system", "font_scale", scale)
        start()
        home = screen("My Pip", "Button")
        assert home.get("selected") == "true"
        screen("Laptop save URL")
        screenshot(folder, f"home-night-{mode}.png")
        tap(screen("Capture & chat", "Button"))
        assert screen("Capture & chat", "Button").get("selected") == "true"
        screen("Send to Pip")
        screenshot(folder, f"capture-night-{mode}.png")
    start("-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", "Training-notes")
    screen("Training-notes", "EditText")
    tap(screen("Save to Pip", "Button", scroll=True))
    screen("Paste the private Wi-Fi save URL from the laptop.", scroll=True)
    print("Installed APK passed home, capture, system share and unpaired recovery checks.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
