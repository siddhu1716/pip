"""Capture Pip's iPhone screens on a simulator for review.

    python3 -u mobile/ios/Checks/screenshots.py DEVICE APP OUT

DEVICE is a simulator UDID. APP is a Debug Pip.app signed with its entitlements: the simulator grants the app group
only to a signed app, and ad hoc signing is enough. OUT receives the PNGs: the empty chat and Settings before pairing,
then a chat with history in light and dark appearance. The history is written into the app group the way Pip and
Save to Pip keep it.
"""
import hashlib
import json
import os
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
# Time for SwiftUI to draw after launch, including the Settings sheet's presentation.
SETTLE = 6
# A second launch is tried only within this many seconds of the first.
BUDGET = 45


def log(message):
    print(message, flush=True)


def simctl(*args, check=True, timeout=60):
    try:
        done = subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        done = subprocess.CompletedProcess(args, 124, "", f"timed out after {timeout} s")
    if check and done.returncode != 0:
        raise SystemExit(f"simctl {' '.join(args)} failed: {done.stderr.strip()}")
    return done


def alive(pid):
    """Simulator apps are Mac processes, so the ID that `simctl launch` prints can be checked here."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def capture(device, path, *arguments):
    """Launches Pip, gives it a moment to draw and saves one screenshot. Launches once more if Pip isn't running."""
    started = time.monotonic()
    for attempt in (1, 2):
        simctl("terminate", device, BUNDLE, check=False, timeout=20)
        launched = simctl("launch", device, BUNDLE, *arguments, check=False, timeout=30)
        # `simctl launch` prints "app.pip.personal: 1234".
        pid = launched.stdout.strip().rpartition(": ")[2]
        if launched.returncode == 0 and pid.isdigit():
            time.sleep(SETTLE)
            if alive(int(pid)):
                shot = simctl("io", device, "screenshot", "--type=png", str(path), check=False, timeout=60)
                if shot.returncode == 0 and alive(int(pid)):
                    log(f"Captured {path.name} in {time.monotonic() - started:.0f} s")
                    return
        log(f"Pip wasn't on screen for {path.name} (attempt {attempt}). {launched.stderr.strip()}")
        if time.monotonic() - started > BUDGET:
            break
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
    started = time.monotonic()
    simctl("bootstatus", device, "-b", timeout=300)
    simctl("status_bar", device, "override", "--time", "9:41", "--dataNetwork", "wifi", "--wifiMode", "active",
           "--wifiBars", "3", "--batteryState", "charged", "--batteryLevel", "100", check=False)
    # The test run left an unsigned Pip, which has no app group.
    simctl("uninstall", device, BUNDLE, check=False)
    simctl("install", device, app, timeout=180)
    simctl("ui", device, "appearance", "light", check=False)
    log(f"Installed the signed build in {time.monotonic() - started:.0f} s")
    # A new build's first launch is slow, so it isn't the one captured.
    simctl("launch", device, BUNDLE, check=False, timeout=60)
    time.sleep(10)
    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    found = simctl("get_app_container", device, BUNDLE, GROUP, check=False)
    group = Path(found.stdout.strip()) if found.returncode == 0 else None
    if group:
        for name in ("PhoneChat", "PhoneCaptures"):
            shutil.rmtree(group / name, ignore_errors=True)
    log(f"Warmed up in {time.monotonic() - started:.0f} s")

    capture(device, out / "chat-empty-light.png")
    capture(device, out / "settings-light.png", "-PipOpenSettings", "YES")
    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    if group is None:
        raise SystemExit(f"Pip has no app group on the simulator, so its build wasn't signed: {found.stderr.strip()}")
    seed(group, out / "chat-empty-light.png", out)
    capture(device, out / "chat-light.png")
    simctl("ui", device, "appearance", "dark", check=False)
    capture(device, out / "chat-dark.png")

    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    simctl("ui", device, "appearance", "light", check=False)
    simctl("status_bar", device, "clear", check=False)
    log(f"Saved {len(list(out.glob('*.png')))} screenshots in {out} in {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
