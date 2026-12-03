"""Configure one powered CoreS3 session over USB for the legacy private-LAN link."""
import argparse
from getpass import getpass
from ipaddress import IPv4Address, IPv4Network
import re
import time
from urllib.parse import urlsplit

import serial


PRIVATE_NETWORKS = tuple(IPv4Network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def frame(ssid, password, save_url):
    name = ssid.encode("utf-8")
    key = password.encode("utf-8")
    if not 1 <= len(name) <= 32 or len(key) > 64 or any(b < 32 or b == 127 for b in name + key):
        raise ValueError("Enter a Wi-Fi name of up to 32 bytes and a password of up to 64 bytes.")
    try:
        url = urlsplit(save_url.strip())
        address = IPv4Address(url.hostname or "")
        port = 80 if url.port is None else url.port
    except ValueError:
        raise ValueError("Use the private save URL copied from Pip.") from None
    token = re.fullmatch(r"/capture/([A-Za-z0-9_-]{1,64})", url.path)
    if (url.scheme != "http" or url.username is not None or url.password is not None or
            not any(address in network for network in PRIVATE_NETWORKS) or not token or
            url.query or url.fragment or port < 1):
        raise ValueError("Use the private save URL copied from Pip.")
    return f"PIP/1 NET {name.hex()} {key.hex() or '-'} {address}:{port} {token[1]}\n".encode("ascii")


def probe(device, timeout=8):
    deadline = time.monotonic() + timeout
    next_probe = 0
    while time.monotonic() < deadline:
        now = time.monotonic()
        if now >= next_probe:
            device.write(b"PIP/1 NET?\n")
            next_probe = now + .5
        if device.readline(160).strip() == b"PIP/1 CORES3 RAM":
            return
    raise TimeoutError("The port did not identify a CoreS3 running Pip's RAM-only setup.")


def send_settings(device, data, timeout=8):
    if device.write(data) != len(data):
        raise OSError("The USB setup message did not finish.")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        reply = device.readline(160).strip()
        if reply == b"PIP/1 NET ACCEPTED":
            return
        if reply == b"PIP/1 NET REJECTED":
            raise ValueError("The CoreS3 rejected these settings.")
    raise TimeoutError("The CoreS3 did not acknowledge the USB setup.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="Windows COM port, such as COM5")
    args = parser.parse_args()
    try:
        # Set control-line levels before opening the port to avoid requesting a board reset.
        device = serial.Serial(baudrate=115200, timeout=.2, write_timeout=3)
        device.dtr = False
        device.rts = False
        device.port = args.port
        with device:
            probe(device)
            print("CoreS3 connected. These settings last until the board resets.")
            settings = frame(input("Wi-Fi name: "), getpass("Wi-Fi password: "),
                             getpass("Private save URL copied from Pip: "))
            send_settings(device, settings)
        print("Settings accepted. The board will try to join the selected Wi-Fi network.")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
