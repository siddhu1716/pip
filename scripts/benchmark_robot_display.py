"""Measure a paired phone command through the focused or idle eyes mapped by the robot simulator."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import random
import sys
import tempfile
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from buddy import App
from endpoint_robot import DeviceClient, VirtualRobot


def displayed(robot, mood):
    state, _ = robot.eyes.states[mood]
    name = robot.frame.itemcget(robot.sprite, "image")
    return robot.frame.winfo_ismapped() and any(
        index // robot.eyes.count == state and str(bitmap) == name
        for index, bitmap in robot.eyes.cache.items()
    )


def measure(trials):
    rng = random.Random(1716)
    results = []
    with ExitStack() as cleanup:
        profile = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
        app = App(tk.Tk(), profile)
        cleanup.callback(app.close)
        app.open_tab(app.desk)
        server, cert = app.start_endpoint("127.0.0.1", 0)
        address = f"https://127.0.0.1:{server.server_port}"
        phone = DeviceClient(address, cert)
        phone.pair(app.endpoints.invite("Timing phone", "phone"))
        client = DeviceClient(address, cert)
        client.pair(app.endpoints.invite("Timing robot", "robot"))
        parent = tk.Toplevel(app.root)
        parent.app = app
        robot = VirtualRobot(parent, client)
        cleanup.callback(robot.destroy)
        sender = cleanup.enter_context(ThreadPoolExecutor(max_workers=1))

        def until(predicate):
            deadline = time.perf_counter() + 8
            while time.perf_counter() < deadline:
                app.root.update()
                if predicate():
                    return time.perf_counter()
                time.sleep(.002)
            raise TimeoutError("The simulator did not show the expected state.")

        until(lambda: displayed(robot, "idle"))
        for trial in range(trials):
            pause = time.perf_counter() + rng.uniform(.02, .8)
            until(lambda: time.perf_counter() >= pause)
            active = trial % 2 == 0
            body = {"active": active, "request_id": f"timing-{trial}"}
            if trial % 4 in (1, 2):
                pending = client.request("focus", body)
                assert pending["requires_approval"]
                action, data = "review", {"id": pending["id"], "allow": True}
            else:
                action, data = "focus", body
            assert app.active != active
            start = time.perf_counter()
            sent = sender.submit(phone.request, action, data)
            end = until(lambda: sent.done() and app.active == active and displayed(robot, "focus" if active else "idle"))
            response = sent.result()
            if action == "review":
                assert response["reviewed"]
            else:
                assert not response["requires_approval"]
            results.append({"action": action, "focus": active, "ms": round((end - start) * 1000, 2)})
        return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Choose a positive number of trials.")
    args.output.write_text(json.dumps(measure(args.trials), indent=2), encoding="utf-8")
