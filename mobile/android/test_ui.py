"""Check the installed companion on a disposable emulator and save its rendered screens."""
import json
import os
import re
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PACKAGE = "app.pip.companion"
ACTIVITY = PACKAGE + "/.PipActivity"
SHARE = PACKAGE + "/.ShareActivity"
# DeliveryJob.SOON: Android runs it once a network is available, without Pip on screen.
DELIVERY_JOB = 1
HOW_TO_PAIR = "On your laptop open Pip Desk → Phone → Pair a phone, then scan the code."
OLD_LINK = ("This pairing link is from an older Pip. On your laptop, open Pip Desk, choose Phone, "
            "then Pair a phone, and scan the new code.")
PAIR_FIRST = "Pair Pip with your laptop first."
ASLEEP = "Your laptop seems to be asleep. Ask again when it's awake. Anything you send will wait for it."
# Pip's flat colours, as on the website and the Desk, and the pear it sits on.
PIP_COLOURS = {"body": (0xa9, 0xd4, 0x70), "leaf": (0x2f, 0x6b, 0x42), "eyes": (0x15, 0x24, 0x1e),
               "pear": (0xd9, 0xf4, 0x93)}


def adb(*args):
    return subprocess.check_output(["adb", *map(str, args)], timeout=30)


def dump():
    adb("shell", "uiautomator", "dump", "/sdcard/pip-interface.xml")
    return ET.fromstring(adb("exec-out", "cat", "/sdcard/pip-interface.xml"))


def screen(text, widget=None, *, scroll=False, desc=None):
    """The first node showing exactly the words of `text`, or matching it when it's a pattern."""
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        tree = dump()
        # A freshly booted emulator can show a system "isn't responding" dialog over Pip.
        busy = next((n for n in tree.iter("node") if n.get("resource-id") == "android:id/aerr_wait"), None)
        if busy is not None:
            tap(busy)
            continue
        for node in tree.iter("node"):
            shown = node.get("text", "").split()
            if text is None:
                matches_text = True
            elif isinstance(text, re.Pattern):
                matches_text = text.search(" ".join(shown)) is not None
            else:
                matches_text = shown == text.split()
            if (matches_text and (desc is None or node.get("content-desc") == desc)
                    and (not widget or node.get("class") == "android.widget." + widget)):
                return node
        if scroll:
            match = re.search(rb"(\d+)x(\d+)", adb("shell", "wm", "size"))
            w, h = map(int, match.groups())
            adb("shell", "input", "swipe", w // 2, h * 3 // 4, w // 2, h // 3, 360)
        time.sleep(.25)
    raise AssertionError(f"Cannot find {text!r} {desc or ''} in {ET.tostring(tree, encoding='unicode')}")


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


def type_text(text):
    # Quoted so the device shell keeps it whole. `input text` reads %s as a space.
    adb("shell", "input", "text", "'" + text.replace(" ", "%s") + "'")


def focus_field():
    tap(screen(None, "EditText"))
    wait_until(lambda: any(node.get("class") == "android.widget.EditText" and node.get("focused") == "true"
                           for node in dump().iter("node")), "the text field to take focus")


def send_message(text):
    focus_field()
    type_text(text)
    # Typed characters reach the app after `input` returns.
    screen(text, "EditText")
    send = screen(None, desc="Send")
    assert send.get("enabled") == "true", send.attrib
    tap(send)


def keyboard_shown():
    return b"mInputShown=true" in adb("shell", "dumpsys", "input_method")


def hide_keyboard():
    """BACK closes the keyboard only while it shows. Otherwise it would close Settings."""
    wait_until(keyboard_shown, "the keyboard to show")
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    wait_until(lambda: not keyboard_shown(), "the keyboard to close")


def share_text(text):
    """Shares text with Pip the way another app's share sheet does."""
    adb("shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain",
        "--es", "android.intent.extra.TEXT", text, "-n", SHARE)


def wait_until(check, what, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(.5)
    raise AssertionError(f"Timed out waiting for {what}")


def phone_saves(home):
    """The words of each phone app save, read without changing the laptop's library."""
    path = Path(home) / "journal.sqlite"
    if not path.exists():
        return []
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=12)) as db:
        try:
            return [row[0] for row in db.execute("""SELECT s.source FROM saves s JOIN source_event e
                ON e.artefact=s.id AND e.origin='Phone app'""")]
        except sqlite3.OperationalError:
            return []


def deliver_in_background(home, text):
    """Runs Pip's delivery job as Android does once a network is available, until the laptop has `text`."""
    for _ in range(6):
        try:
            adb("shell", "cmd", "jobscheduler", "run", "-f", PACKAGE, DELIVERY_JOB)
        except subprocess.CalledProcessError as missing:
            # Android may already have run the job and Pip cancelled it with nothing left to send.
            if text in phone_saves(home):
                return
            raise AssertionError(f"Pip didn't schedule its delivery job: {missing.output!r}") from missing
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if text in phone_saves(home):
                return
            time.sleep(.5)
    raise AssertionError(f"The delivery job didn't send {text!r}: {phone_saves(home)}")


def window():
    """The window that has focus."""
    found = re.search(r"mCurrentFocus=(.*)", adb("shell", "dumpsys", "window").decode("utf-8", "replace"))
    return found.group(1).strip() if found else ""


def assert_pip_stays_closed():
    """Sharing confirms with a toast and returns to the app the user shared from."""
    deadline = time.monotonic() + 10
    focus = ""
    while time.monotonic() < deadline:
        focus = window()
        if focus and focus != "null" and PACKAGE not in focus:
            return
        time.sleep(.5)
    raise AssertionError(f"Pip took the screen after a share: {focus}")


def check_camera():
    """Take photo hands over to the phone's camera app. Closing the camera returns to the chat with nothing attached."""
    resolved = adb("shell", "cmd", "package", "resolve-activity", "--brief", "-a", "android.media.action.IMAGE_CAPTURE")
    component = resolved.decode("utf-8", "replace").split()[-1]
    assert "/" in component, f"No camera app takes photos for other apps: {resolved!r}"
    camera = component.split("/")[0]
    start()
    tap(screen(None, "Button", desc="Attach"))
    tap(screen("Take photo", "Button"))
    wait_until(lambda: camera in window(), f"{camera} to open")
    # An emulator draws the camera preview in software, so close it at once.
    adb("shell", "am", "force-stop", camera)
    screen("Message Pip", "EditText")
    assert all(node.get("content-desc") != "Remove attachment" for node in dump().iter("node")), "A cancelled photo was attached"


class Relay:
    """The laptop's place on the network. Stopping it leaves the laptop unreachable, as when it sleeps,
    while its certificate and the phone's pairing stay the same."""

    def __init__(self, laptop_port):
        self.laptop_port = laptop_port
        self.port = 0
        self.server = None
        self.links = []
        self.start()

    def start(self):
        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", self.port))
        server.listen(8)
        server.settimeout(.2)
        self.port = server.getsockname()[1]
        self.server = server
        threading.Thread(target=self.serve, args=(server,), daemon=True).start()

    def serve(self, server):
        while self.server is server:
            try:
                phone, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            phone.settimeout(None)
            try:
                laptop = socket.create_connection(("127.0.0.1", self.laptop_port), timeout=10)
                laptop.settimeout(None)
            except OSError:
                phone.close()
                continue
            self.links += [phone, laptop]
            for source, sink in ((phone, laptop), (laptop, phone)):
                threading.Thread(target=self.forward, args=(source, sink), daemon=True).start()

    @staticmethod
    def forward(source, sink):
        try:
            while data := source.recv(65536):
                sink.sendall(data)
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def stop(self):
        server, self.server = self.server, None
        if server:
            server.close()
        for link in self.links:
            try:
                link.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            link.close()
        self.links = []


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


def verify_paired_delivery(folder):
    from saved_items import SavedItems

    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        link = Laptop(home)
        relay = Relay(link.port)
        try:
            invite = dict(parse_qsl(urlsplit(link.invite("Emulator")["link"]).query))
            # The emulator's 10.0.2.2 routes to loopback on the CI host, where the relay forwards to the receiver.
            # The pin doesn't depend on the address.
            invite["u"] = f"https://10.0.2.2:{relay.port}"
            laptop = invite["n"]
            adb("shell", "am", "force-stop", PACKAGE)
            # Quoted so the device shell keeps the link whole.
            adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW",
                "-d", f"'pip://pair?{urlencode(invite)}'", PACKAGE)
            screen(f"Paired with {laptop}.")
            screen("Your laptop doesn't offer asking questions or desk focus yet.", scroll=True)
            tap(screen("Done", "Button"))
            screen(f"Connected to {laptop}")

            # A note sent in the chat reaches the laptop.
            send_message("Training-notes")
            screen("Delivered ✓")
            wait_until(lambda: "Training-notes" in phone_saves(home), "the note to reach the laptop")
            # A question gets the laptop's search answer and isn't saved.
            send_message("Training-notes?")
            screen(re.compile(r"^Training-notes Saved \d{4}-\d{2}-\d{2}"))
            screenshot(folder, "paired-chat.png")

            # While the laptop sleeps, a question gets an explanation and a note waits on the phone.
            relay.stop()
            send_message("Training-notes?")
            screen(ASLEEP)
            send_message("Sleepy-notes")
            screen("Waiting")
            screen(f"1 waiting · sends when {laptop} is awake")
            screenshot(folder, "waiting-chat.png")
            # Once the laptop is back, Android's delivery job sends it without Pip on screen or a resend.
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            relay.start()
            deliver_in_background(home, "Sleepy-notes")
            adb("shell", "am", "start", "-W", "-n", ACTIVITY)
            screen(f"Delivered 1 save to {laptop}.")

            # Sharing from another app sends straight to the laptop without opening the chat.
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            share_text("Shared-notes")
            wait_until(lambda: "Shared-notes" in phone_saves(home), "the shared note to reach the laptop")
            assert_pip_stays_closed()
            # The conversation is still there after a restart.
            start()
            screen("Shared-notes")
            screen("Delivered ✓")
            screenshot(folder, "history-chat.png")
            with SavedItems(home).connection() as db:
                saved = db.execute("""SELECT s.source FROM saves s JOIN source_event e
                    ON e.artefact=s.id AND e.origin='Phone app'""").fetchall()
            assert sorted(row["source"] for row in saved) == ["Shared-notes", "Sleepy-notes", "Training-notes"], \
                [tuple(row) for row in saved]
        finally:
            relay.stop()
            link.stop()


def bounds(node):
    return tuple(map(int, re.findall(r"\d+", node.get("bounds"))))


def capture():
    """A raw screen capture. The emulator sometimes returns nothing right after another capture."""
    for _ in range(10):
        raw = adb("exec-out", "screencap")
        if len(raw) >= 12:
            width, height, _ = struct.unpack_from("<III", raw)
            if len(raw) >= 12 + width * height * 4:
                return raw
        time.sleep(.5)
    raise AssertionError("The emulator returned no complete screen capture")


def colour_shares(node):
    """The share of the node's on-screen pixels in each of Pip's colours, from a raw screen capture."""
    raw = capture()
    width, height, kind = struct.unpack_from("<III", raw)
    assert kind in (1, 2), f"Expected RGBA or RGBX pixels, not format {kind}"
    pixels = raw[len(raw) - width * height * 4:]
    x1, y1, x2, y2 = bounds(node)
    counts = dict.fromkeys(PIP_COLOURS, 0)
    for y in range(y1, y2):
        row = pixels[(y * width + x1) * 4:(y * width + x2) * 4]
        for i in range(0, len(row), 4):
            for name, colour in PIP_COLOURS.items():
                if all(abs(row[i + c] - colour[c]) <= 8 for c in range(3)):
                    counts[name] += 1
    area = (x2 - x1) * (y2 - y1)
    return {name: count / area for name, count in counts.items()}


def check_pip(folder, mode):
    """Pip is the only character: Settings offers no look to choose, and the chat and the launcher show Pip."""
    screen("Delivery", scroll=True)
    w, h = map(int, re.search(rb"(\d+)x(\d+)", adb("shell", "wm", "size")).groups())
    adb("shell", "input", "swipe", w // 2, h * 3 // 4, w // 2, h // 3, 360)
    shown = [(node.get("text"), node.get("class")) for node in dump().iter("node")]
    assert not any(text in ("Choose your Pip", "Sprout", "Robot") or kind == "android.widget.RadioButton"
                   for text, kind in shown), shown
    start()
    title = screen("Pip", "TextView")
    portrait = next(node for node in dump().iter("node")
                    if node.get("class") == "android.widget.ImageView" and bounds(node)[2] <= bounds(title)[0])
    shares = colour_shares(portrait)
    assert shares["body"] > .12 and shares["leaf"] > .003 and shares["eyes"] > .005, shares
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    adb("shell", "input", "swipe", w // 2, h * 4 // 5, w // 2, h // 5, 300)
    icon = screen("Pip", scroll=True)
    screenshot(folder, f"launcher-night-{mode}.png")
    shares = colour_shares(icon)
    assert shares["pear"] > .05 and shares["body"] > .02 and shares["eyes"] > .002, shares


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
        screen("Send Pip anything")
        screen("Screenshots, reels, links and notes go to your laptop. Ask a question to find them later.")
        screen("Not paired · Tap to pair")
        assert screen(None, desc="Send").get("enabled") == "false"
        screen(None, "Button", desc="Attach")
        screenshot(folder, f"chat-night-{mode}.png")
        tap(screen(None, desc="Settings"))
        screen("Pairing link")
        screen(HOW_TO_PAIR + " You can also paste its link here.", scroll=True)
        screenshot(folder, f"settings-night-{mode}.png")
        check_pip(folder, mode)
    # Before pairing, the chat keeps the message and offers to pair.
    start()
    send_message("Training-notes")
    screen(PAIR_FIRST)
    screen("Training-notes", "EditText")
    tap(screen("Pair with your laptop", "Button"))
    screen("Pairing link")
    # A share before pairing opens pairing rather than saving.
    adb("shell", "am", "force-stop", PACKAGE)
    share_text("Training-notes")
    screen("Pairing link")
    focus_field()
    adb("shell", "input", "text", "http://10.0.2.2:47632/capture/emulator-test")
    hide_keyboard()
    tap(screen("Pair", "Button", scroll=True))
    screen(OLD_LINK)
    verify_paired_delivery(folder)
    check_camera()
    print("Installed APK passed the chat, Pip in the chat and launcher, camera handoff, unpaired recovery, "
          "old-link refusal, pinned pairing, delivery to Pip Desk, waiting while the laptop sleeps, background delivery, "
          "sharing and search.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
