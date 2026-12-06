"""Run the installed UI test with remote sockets blocked on a disposable GitHub Mac."""

import os
import re
import socket
import subprocess
import sys
import time


def pf(*args, **kwargs):
    return subprocess.run(["/usr/bin/sudo", "-n", "/sbin/pfctl", *args], text=True, **kwargs)


def restore(anchor, token):
    try:
        pf("-a", anchor, "-F", "rules", check=True)
    finally:
        pf("-X", token, check=True)


def online(peer):
    try:
        with socket.create_connection(peer, timeout=5):
            return True
    except OSError:
        return False


def main():
    command = sys.argv[1:]
    if os.environ.get("GITHUB_ACTIONS") != "true":
        print("Developer Mac: checking installed recovery with the current network settings.", flush=True)
        return subprocess.run(command).returncode
    if (os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or
            sys.platform != "darwin" or os.environ.get("RUNNER_OS") != "macOS"):
        raise SystemExit("The disposable Mac test requires a GitHub-hosted macOS runner")
    if command[0] == "--restore-after":
        time.sleep(150)
        restore(*command[1:])
        return 0

    # Resolve once, then probe the same remote HTTPS endpoint with fresh sockets.
    # Keeping loopback available lets XCTest communicate with the UI test host.
    peer = (socket.gethostbyname("github.com"), 443)
    if not online(peer):
        raise SystemExit("Cannot reach the comparison endpoint before the offline test")
    rules = pf("-sr", capture_output=True, check=True).stdout
    if 'anchor "com.apple/*"' not in rules:
        raise SystemExit("The runner has no system filter anchor for a temporary test rule")
    anchor = f"com.apple/pip-desk-acceptance-{os.getpid()}"
    rule = f"block return out quick on ! lo0 proto {{ tcp udp }} all user {os.getuid()}\n"
    pf("-n", "-a", anchor, "-f", "-", input=rule, check=True)
    ref = pf("-E", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True).stdout
    token = re.search(r"Token\s*:\s*(\d+)", ref)
    if not token:
        raise SystemExit(f"Could not read the packet-filter reference: {ref}")
    token = token.group(1)
    watchdog = None
    try:
        watchdog = subprocess.Popen([sys.executable, __file__, "--restore-after", anchor, token],
                                    start_new_session=True, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pf("-a", anchor, "-f", "-", input=rule, check=True)
        if online(peer):
            raise SystemExit("The runner user can still open a remote socket")
        print("Remote TCP denied. Launching installed Pip Desk with the runner user offline.", flush=True)
        outcome = subprocess.run(command, timeout=125)
        if online(peer):
            raise SystemExit("Remote connectivity returned during the installed test")
    finally:
        restore(anchor, token)
        if watchdog is not None:
            watchdog.terminate()
            watchdog.wait()
    if not online(peer):
        raise SystemExit("Failed to verify connectivity after removing the temporary rule")
    print("Connectivity restored after installed recovery.", flush=True)
    return outcome.returncode


if __name__ == "__main__":
    sys.exit(main())
