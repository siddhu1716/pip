"""Pair the iPhone's Swift networking code with a real Pip Desk receiver over pinned TLS.

    python3 mobile/ios/Checks/https_pairing.py WORKDIR CLIENT [CLIENT...]

CLIENT runs mobile/ios/Checks/ReceiverClient.swift compiled with the shared iPhone sources. The receiver listens
on this Mac's private address, as Pip Desk does. It needs cryptography and, on a Mac, keyring with an unlocked
Keychain. The client gets a scratch folder and the pairing link as its last two arguments.
"""
import ipaddress
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from phone_link import PRIVATE, lan_address  # noqa: E402
from saved_items import SavedItems  # noqa: E402


def private_address():
    try:
        found = subprocess.run(["ipconfig", "getifaddr", "en0"], capture_output=True, text=True, timeout=10)
        address = found.stdout.strip() if found.returncode == 0 else ""
    except OSError:
        address = ""
    address = address or lan_address() or ""
    try:
        private = any(ipaddress.ip_address(address) in network for network in PRIVATE)
    except ValueError:
        private = False
    if not private:
        raise SystemExit(f"This Mac has no private IPv4 address ({address or 'none found'}). Pip pairs only on a private network.")
    return address


def main(work, client):
    work = Path(work)
    profile = work / "phone"
    receiver = subprocess.Popen(
        [sys.executable, str(ROOT / "phone_link.py"), "--profile", str(profile), "--host", private_address(), "--port", "0"],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    )
    try:
        def ask(request):
            receiver.stdin.write(json.dumps(request) + "\n")
            receiver.stdin.flush()
            return json.loads(receiver.stdout.readline())

        ready = json.loads(receiver.stdout.readline() or "{}")
        if not ready.get("ready"):
            raise SystemExit(f"Pip Desk's receiver didn't start: {ready}")
        link = ask({"invite": "CI iPhone"})["invite"]["link"]
        assert link.startswith("pip://pair?") and ready["fingerprint"] in link, link
        subprocess.run([*client, str(work / "iphone"), link], check=True, timeout=180)
        devices = ask({"devices": True})["devices"]
        assert devices == [], f"The client unpaired but the laptop still lists {devices}"
        receiver.stdin.close()
        assert receiver.wait(timeout=60) == 0, "The receiver didn't stop when its input closed."
    finally:
        if receiver.poll() is None:
            receiver.kill()
    with SavedItems(profile).connection() as db:
        rows = [tuple(row) for row in db.execute(
            """SELECT s.kind, s.note FROM saves s JOIN source_event e ON e.artefact=s.id AND e.origin='Phone app'
            ORDER BY s.kind"""
        )]
    assert rows == [("Image", "Measure the sleeve"), ("Link", "Fit the lamp")], rows
    print("Pip Desk kept the PNG and the link from the paired iPhone client and refused it after unpairing.")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2:])
