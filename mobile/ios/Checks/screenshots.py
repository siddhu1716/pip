"""Capture Pip's iPhone screens on a simulator for review.

    python3 -u mobile/ios/Checks/screenshots.py DEVICE APP OUT

DEVICE is a simulator UDID. APP is a Debug Pip.app signed with its entitlements: the simulator grants the app group
only to a signed app, and ad hoc signing is enough. OUT receives the PNGs: Settings and the empty chat before pairing,
then a chat with history in light and dark appearance, then the chat and Settings with the Robot look. The history is
written into the app group the way Pip and Save to Pip keep it. A screen that stays blank is relaunched with longer
waits, then Pip's log is printed.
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

ROOT = Path(__file__).resolve().parents[3]
BUNDLE = "app.pip.personal"
GROUP = "group." + BUNDLE
# Foundation encodes a date as seconds since 1 January 2001.
FOUNDATION_EPOCH = 978307200
# Seconds after a launch before Pip's screen is checked. A blank screen is relaunched with the next, longer wait.
WAITS = (8, 20, 40)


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


def sips(*args):
    return subprocess.run(["sips", *args], capture_output=True, timeout=60)


def alive(pid):
    """Simulator apps are Mac processes, so the ID that `simctl launch` prints can be checked here."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def blank(path):
    """Whether a screenshot is one flat color between the status bar and the home indicator, as before Pip draws.
    sips shrinks it to 32 by 64 uncompressed pixels. Without them, a PNG under 120 KB counts as blank."""
    small = path.with_name(path.stem + "-small.bmp")
    try:
        if sips("-s", "format", "bmp", "-z", "64", "32", str(path), "--out", str(small)).returncode != 0:
            raise ValueError("sips couldn't shrink the screenshot")
        data = small.read_bytes()
        start = int.from_bytes(data[10:14], "little")
        width = int.from_bytes(data[18:22], "little", signed=True)
        height = int.from_bytes(data[22:26], "little", signed=True)
        depth = int.from_bytes(data[28:30], "little") // 8
        if depth not in (3, 4) or width <= 0 or height == 0:
            raise ValueError("unexpected bitmap")
        stride = (width * depth + 3) // 4 * 4
        rows = abs(height)
        levels = []
        for row in range(rows):
            # Bitmap rows run bottom-up unless the height is negative.
            line = rows - 1 - row if height > 0 else row
            if rows * 0.1 <= line <= rows * 0.95:
                levels += [sum(data[start + row * stride + x * depth:][:3]) for x in range(width)]
        return max(levels) - min(levels) < 30
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return path.stat().st_size < 120_000
    finally:
        if small.exists():
            small.unlink()


def launch(device, *arguments):
    """Starts Pip afresh. Returns its process ID, or None if it didn't start."""
    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    launched = simctl("launch", "--terminate-running-process", device, BUNDLE, *arguments, check=False, timeout=60)
    # `simctl launch` prints "app.pip.personal: 1234".
    pid = launched.stdout.strip().rpartition(": ")[2]
    if launched.returncode == 0 and pid.isdigit():
        return int(pid)
    log(f"Pip didn't launch. {launched.stderr.strip()}")
    return None


def diagnose(device, pid, work):
    """Why Pip might not have drawn: its log for the last 2 minutes, launchd's entry for it, and its threads."""
    log("::group::Pip's log for the last 2 minutes (last 80 lines)")
    shown = simctl("spawn", device, "log", "show", "--last", "2m", "--style", "compact",
                   "--predicate", 'process == "Pip"', check=False, timeout=180)
    for line in (shown.stdout or shown.stderr).splitlines()[-80:]:
        log(line)
    log("::endgroup::")
    log("launchctl list | grep -i pip:")
    for line in simctl("spawn", device, "launchctl", "list", check=False).stdout.splitlines():
        if "pip" in line.lower():
            log("  " + line)
    if pid is None or not alive(pid):
        return
    # A 1-second sample shows whether Pip's main thread is drawing or waiting on something.
    report = work / "pip-sample.txt"
    try:
        subprocess.run(["sample", str(pid), "1", "-file", str(report)], capture_output=True, timeout=120)
        graph = report.read_text(errors="replace").split("Call graph:", 1)[1].splitlines()[:60]
        log("::group::Pip's threads, sampled for 1 s (first 60 lines)")
        for line in graph:
            log(line)
        log("::endgroup::")
    except (OSError, IndexError, subprocess.TimeoutExpired) as error:
        log(f"Couldn't sample Pip: {error!r}")
    finally:
        if report.exists():
            report.unlink()


def capture(device, path, *arguments):
    """Launches Pip and saves a screenshot once it has drawn. A blank screen, or a Pip that isn't running, gets a real
    relaunch and a longer wait: the checks come 8, 20 and 40 s after their launches."""
    started = time.monotonic()
    pid, kept = None, False
    for wait in WAITS:
        pid = launch(device, *arguments)
        if pid is None:
            continue
        time.sleep(wait)
        if not alive(pid):
            log(f"Pip stopped within {wait} s of launching for {path.name}.")
            continue
        if simctl("io", device, "screenshot", "--type=png", str(path), check=False, timeout=60).returncode != 0:
            log(f"The simulator didn't take {path.name}.")
            continue
        kept = True
        if not blank(path):
            log(f"Captured {path.name} {wait} s after its launch ({time.monotonic() - started:.0f} s in all)")
            return
        log(f"{path.name} was blank {wait} s after its launch.")
    diagnose(device, pid, path.parent)
    if not kept:
        raise SystemExit(f"Couldn't capture {path.name}.")
    log(f"::warning::{path.name} was still blank after three launches.")


def new_id():
    return str(uuid.uuid4()).upper()


def seed(group, work):
    """A screenshot and a reel that waited for the laptop, Pip's notice that they arrived, a question and its answer,
    and a note still waiting."""
    chat, queue = group / "PhoneChat", group / "PhoneCaptures"
    chat.mkdir(parents=True, exist_ok=True)
    photo = new_id()
    picture = chat / f"{photo}.jpg"
    # The saved-items card from the website's picture of Pip Desk stands in for a shared screenshot.
    desk = ROOT / "website" / "dist" / "assets" / "mac-desk.png"
    card = work / "card.png"
    cropped = sips("--cropToHeightWidth", "330", "475", "--cropOffset", "360", "500", str(desk), "--out", str(card))
    made = sips("-s", "format", "jpeg", "-Z", "660", str(card if cropped.returncode == 0 else desk), "--out", str(picture))
    if made.returncode != 0:
        raise SystemExit(f"sips couldn't make the screenshot bubble's picture: {made.stderr.decode().strip()}")
    if card.exists():
        card.unlink()
    reel = "https://www.instagram.com/reel/C9x2hinge/"
    note = new_id()
    lines = [
        {"id": photo, "sender": "me", "text": "Hinge search in Pip Desk", "media": "image", "size": desk.stat().st_size,
         "thumbnail": picture.name, "capture": new_id(), "delivery": "delivered"},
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
    log(f"Booted the simulator in {time.monotonic() - started:.0f} s")
    simctl("status_bar", device, "override", "--time", "9:41", "--dataNetwork", "wifi", "--wifiMode", "active",
           "--wifiBars", "3", "--batteryState", "charged", "--batteryLevel", "100", check=False)
    # The test run left an unsigned Pip, which has no app group.
    simctl("uninstall", device, BUNDLE, check=False)
    simctl("install", device, app, timeout=180)
    simctl("ui", device, "appearance", "light", check=False)
    log(f"Installed the signed build in {time.monotonic() - started:.0f} s")
    # A new build's first launch is slow, so it isn't the one captured.
    launch(device)
    time.sleep(10)
    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    found = simctl("get_app_container", device, BUNDLE, GROUP, check=False)
    group = Path(found.stdout.strip()) if found.returncode == 0 else None
    if group:
        for name in ("PhoneChat", "PhoneCaptures"):
            shutil.rmtree(group / name, ignore_errors=True)
    log(f"Warmed up in {time.monotonic() - started:.0f} s")

    # Settings comes first, so Pip has drawn once before the empty chat, the first screen a new owner sees.
    capture(device, out / "settings-light.png", "-PipOpenSettings", "YES")
    capture(device, out / "chat-empty-light.png")
    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    if group is None:
        raise SystemExit(f"Pip has no app group on the simulator, so its build wasn't signed: {found.stderr.strip()}")
    seed(group, out)
    capture(device, out / "chat-light.png")
    simctl("ui", device, "appearance", "dark", check=False)
    capture(device, out / "chat-dark.png")
    # Choose your Pip: the chat and Settings draw the Robot look.
    capture(device, out / "chat-robot-dark.png", "-PipLook", "robot")
    capture(device, out / "settings-robot-dark.png", "-PipOpenSettings", "YES", "-PipLook", "robot")

    simctl("terminate", device, BUNDLE, check=False, timeout=20)
    simctl("ui", device, "appearance", "light", check=False)
    simctl("status_bar", device, "clear", check=False)
    log(f"Saved {len(list(out.glob('*.png')))} screenshots in {out} in {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
