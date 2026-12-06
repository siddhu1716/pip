"""Capture Pip's iPhone screens on a simulator for review.

    python3 mobile/ios/Checks/screenshots.py DEVICE APP OUT

DEVICE is a simulator UDID. APP is a Debug Pip.app signed with its entitlements: the simulator grants the app group
only to a signed app, and ad hoc signing is enough. OUT receives the PNGs: the empty chat and Settings before pairing,
then a chat with history in light and dark appearance. The history is written into the app group the way Pip and
Save to Pip keep it.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

BUNDLE = "app.pip.personal"
GROUP = "group." + BUNDLE
# Foundation encodes a date as seconds since 1 January 2001.
FOUNDATION_EPOCH = 978307200


def simctl(*args, check=True):
    done = subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=180)
    if check and done.returncode != 0:
        raise SystemExit(f"simctl {' '.join(args)} failed: {done.stderr.strip()}")
    return done


def running(device):
    return f"UIKitApplication:{BUNDLE}" in simctl("spawn", device, "launchctl", "list", check=False).stdout


def capture(device, path, *arguments):
    """Launches Pip and keeps a screenshot once two in a row match. Launches once more if Pip isn't running."""
    for attempt in (1, 2):
        simctl("terminate", device, BUNDLE, check=False)
        launched = simctl("launch", device, BUNDLE, *arguments, check=False)
        previous = None
        if launched.returncode == 0:
            for _ in range(8):
                time.sleep(2)
                if simctl("io", device, "screenshot", "--type=png", str(path), check=False).returncode != 0:
                    continue
                current = path.read_bytes()
                if current == previous:
                    break
                previous = current
        if previous is not None and running(device):
            print(f"Captured {path.name}")
            return
        print(f"Pip wasn't on screen for {path.name} (attempt {attempt}). {launched.stderr.strip()}")
    raise SystemExit(f"Couldn't capture {path.name}.")


def png_width(path):
    return int.from_bytes(path.read_bytes()[16:20], "big")


def new_id():
    return str(uuid.uuid4()).upper()


def seed(group, screenshot, work):
    """A screenshot and a reel that waited for the laptop, Pip's notice that they arrived, a question and its answer,
    and a note still waiting."""
    chat, queue = group / "PhoneChat", group / "PhoneCaptures"
    chat.mkdir(parents=True, exist_ok=True)
    photo = new_id()
    # The middle of the empty chat stands in for a shared screenshot.
    width = png_width(screenshot)
    middle = work / "middle.png"
    subprocess.run(["sips", "--cropToHeightWidth", str(width * 9 // 10), str(width), str(screenshot), "--out", str(middle)],
                   check=True, capture_output=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-Z", "660", str(middle), "--out", str(chat / f"{photo}.jpg")],
                   check=True, capture_output=True)
    middle.unlink()
    reel = "https://www.instagram.com/reel/C9x2hinge/"
    note = new_id()
    lines = [
        {"id": photo, "sender": "me", "text": "The new Pip home", "media": "image", "size": screenshot.stat().st_size,
         "thumbnail": f"{photo}.jpg", "capture": new_id(), "delivery": "delivered"},
        {"id": new_id(), "sender": "me", "text": reel, "link": "www.instagram.com", "capture": new_id(), "delivery": "delivered"},
        {"id": new_id(), "sender": "pip", "text": "Delivered 2 saves to Sid's MacBook."},
        {"id": new_id(), "sender": "me", "text": "Where did I save the hinge reel?"},
        {"id": new_id(), "sender": "pip", "text": f"Brass hinge reel\nSaved 2026-12-05\n{reel}"},
        {"id": new_id(), "sender": "me", "text": "Order 40 mm brass hinges", "capture": note, "delivery": "waiting"},
    ]
    (chat / "history.json").write_text(json.dumps(lines), encoding="utf-8")
    # The note is still in the queue, so Pip keeps showing it as waiting.
    item = queue / note
    item.mkdir(parents=True, exist_ok=True)
    (item / "body").write_bytes("Order 40 mm brass hinges".encode())
    capture_item = {"id": note, "destination": hashlib.sha256(b"Sid's MacBook").hexdigest(), "type": "text/plain",
                    "reason": "", "created": time.time() - FOUNDATION_EPOCH}
    (item / "item.json").write_text(json.dumps(capture_item), encoding="utf-8")


def main(device, app, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    simctl("bootstatus", device, "-b")
    simctl("status_bar", device, "override", "--time", "9:41", "--dataNetwork", "wifi", "--wifiMode", "active",
           "--wifiBars", "3", "--batteryState", "charged", "--batteryLevel", "100", check=False)
    # The test run left an unsigned Pip, which has no app group.
    simctl("uninstall", device, BUNDLE, check=False)
    simctl("install", device, app)
    simctl("ui", device, "appearance", "light")
    # A new build's first launch is slow, so it isn't the one captured.
    simctl("launch", device, BUNDLE, check=False)
    time.sleep(15)
    simctl("terminate", device, BUNDLE, check=False)
    found = simctl("get_app_container", device, BUNDLE, GROUP, check=False)
    group = Path(found.stdout.strip()) if found.returncode == 0 else None
    if group:
        for name in ("PhoneChat", "PhoneCaptures"):
            shutil.rmtree(group / name, ignore_errors=True)

    capture(device, out / "chat-empty-light.png")
    capture(device, out / "settings-light.png", "-PipOpenSettings", "YES")
    simctl("terminate", device, BUNDLE, check=False)
    if group is None:
        raise SystemExit(f"Pip has no app group on the simulator, so its build wasn't signed: {found.stderr.strip()}")
    seed(group, out / "chat-empty-light.png", out)
    capture(device, out / "chat-light.png")
    simctl("ui", device, "appearance", "dark")
    capture(device, out / "chat-dark.png")

    simctl("terminate", device, BUNDLE, check=False)
    simctl("ui", device, "appearance", "light")
    simctl("status_bar", device, "clear", check=False)
    print(f"Saved {len(list(out.glob('*.png')))} screenshots in {out}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
