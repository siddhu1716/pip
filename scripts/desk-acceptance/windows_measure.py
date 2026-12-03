"""Native-process measurements for the disposable, installed Windows Desk."""
import ctypes
from concurrent.futures import Future, ThreadPoolExecutor
from ctypes import wintypes
import json
import math
import os
import platform
import statistics
import struct
import time

from pywinauto.uia_defines import IUIA
import win32api
import win32gui
import win32process
from win32com.client import GetObject


def write_sample(evidence, name, values):
    (evidence / f"windows-{name}.json").write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    print(f"Windows {name} evidence written", flush=True)


def process_architecture(pid, executable):
    machines = {0x8664: "x64", 0xAA64: "arm64"}
    with executable.open("rb") as image:
        if image.read(2) != b"MZ":
            raise AssertionError("The installed executable lacks a DOS header")
        image.seek(0x3c)
        offset, = struct.unpack("<I", image.read(4))
        image.seek(offset)
        if image.read(4) != b"PE\0\0":
            raise AssertionError("The installed executable lacks a PE header")
        image_machine, = struct.unpack("<H", image.read(2))
    handle = win32api.OpenProcess(0x1000, False, pid)
    try:
        native, emulated = wintypes.USHORT(), wintypes.USHORT()
        if not ctypes.windll.kernel32.IsWow64Process2(wintypes.HANDLE(int(handle)),
                                                      ctypes.byref(emulated), ctypes.byref(native)):
            raise ctypes.WinError()
    finally:
        handle.Close()
    expected = os.environ["PIP_DESK_EXPECTED_ARCH"]
    if emulated.value != 0 or machines.get(native.value) != expected or machines.get(image_machine) != expected:
        raise AssertionError(f"Unexpected package/host architecture: PE {image_machine:#06x}, "
                             f"native {native.value:#06x}, emulated {emulated.value:#06x}, expected {expected}")
    return {"native_host": expected, "installed_pe": machines[image_machine], "emulated": False,
            "ui_driver_arch": platform.machine(), "installer": os.environ["PIP_DESK_INSTALLER"],
            "measurement": "cold first process launch to accessible Choose screenshot on a fresh runner and profile"}


def submit_native_input(hwnd, field_name, query, dispatched):
    # Each thread owns its own COM apartment and UIA interfaces. Chromium can
    # keep SetValue busy while another native client is able to observe the UI.
    import comtypes
    import comtypes.client
    from comtypes.gen import UIAutomationClient as api
    comtypes.CoInitialize()
    try:
        uia = comtypes.client.CreateObject(api.CUIAutomation, interface=api.IUIAutomation)
        root = uia.ElementFromHandle(hwnd)
        field = root.FindFirst(4, uia.CreateAndCondition(uia.CreatePropertyCondition(30005, field_name),
                                                        uia.CreatePropertyCondition(30003, 50004)))  # Edit
        setter = field.GetCurrentPattern(10002).QueryInterface(api.IUIAutomationValuePattern)
        dispatched.set_result(time.perf_counter())
        setter.SetValue(query)
        return time.perf_counter()
    except Exception as error:
        if not dispatched.done():
            dispatched.set_exception(error)
        raise
    finally:
        comtypes.CoUninitialize()


def measure_search(desk, search, legacy, evidence):
    uia = IUIA().iuia
    root = desk.element_info.element
    visible = uia.CreatePropertyCondition(30022, False)  # UIA_IsOffscreenPropertyId
    field_name = search.element_info.name
    previous = "deliberately unmatched initial timing query"
    search.iface_value.SetValue(previous)
    deadline = time.perf_counter() + 15
    empty = uia.CreatePropertyCondition(30005, "No matching screenshots")
    while search.iface_value.CurrentValue != previous or not root.FindFirst(4, empty):
        if time.perf_counter() >= deadline:
            raise AssertionError("Could not establish an empty search before the timing sample")
        time.sleep(.015)

    samples = []
    with ThreadPoolExecutor(max_workers=1) as writer:
        for query, wanted in legacy.queries:
            named = uia.CreatePropertyConditionEx(30005, wanted.strip(), 2)  # Name, MatchSubstring
            shown = uia.CreateAndCondition(named, visible)
            if search.iface_value.CurrentValue != previous or root.FindFirst(4, named):
                raise AssertionError(f"Unexpected prior input or pre-existing search result for {query!r}")
            dispatch = Future()
            sent = writer.submit(submit_native_input, desk.handle, field_name, query, dispatch)
            started = dispatch.result(timeout=15)
            last_prior = started
            accepted = None
            while time.perf_counter() - started < 15:
                if sent.done():
                    sent.result()  # Surface a native input failure immediately.
                if accepted is None:
                    before_read = time.perf_counter()
                    value = search.iface_value.CurrentValue
                    if value == previous:
                        last_prior = before_read
                    elif value == query:
                        accepted = time.perf_counter()
                    else:
                        raise AssertionError(f"Unexpected value while entering {query!r}: {value!r}")
                if accepted is not None and root.FindFirst(4, shown):
                    result_at = time.perf_counter()
                    break
                time.sleep(.012)
            else:
                raise AssertionError(f"Search {query!r} did not show its expected result {wanted!r}")
            returned = sent.result(timeout=15)
            samples.append({"query": query, "expected": wanted,
                            "latency_ms": (result_at - last_prior) * 1000,
                            "dispatch_to_result_ms": (result_at - started) * 1000,
                            "last_prior_input_ms": (last_prior - started) * 1000,
                            "first_new_input_ms": (accepted - started) * 1000,
                            "setter_return_ms": (returned - started) * 1000})
            previous = query
    timings = sorted(row["latency_ms"] for row in samples)
    raw = sorted(row["dispatch_to_result_ms"] for row in samples)
    percentile = math.ceil(.95 * len(timings)) - 1
    write_sample(evidence, "search", {
        "imported_items": 200, "separately_saved_screenshots": 1, "queries": len(samples),
        "mode": "everyday library, literal project, component and decision phrases",
        "measurement": "Last confirmed prior input (timestamp before UIA read) to first visible expected result, "
                       "with actual new input observed. Raw series starts before native SetValue dispatch.",
        "median_ms": statistics.median(timings), "p95_ms": timings[percentile],
        "dispatch_to_result_median_ms": statistics.median(raw), "dispatch_to_result_p95_ms": raw[percentile],
        "samples": samples,
    })


def cpu_ticks(handle):
    values = [wintypes.FILETIME() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(handle)), *(ctypes.byref(t) for t in values)):
        raise ctypes.WinError()
    return sum((t.dwHighDateTime << 32) + t.dwLowDateTime for t in values[2:])


def measure_idle(pid, evidence):
    # Track the app's process tree. Holding query handles preserves the CPU
    # counters of a WebView child which exits during the sample.
    wmi = GetObject("winmgmts:")
    handles = {}
    names = {}

    def foreground():
        window = win32gui.GetForegroundWindow()
        return bool(window) and win32process.GetWindowThreadProcessId(window)[1] == pid

    def discover():
        rows = [(int(p.ProcessId), int(p.ParentProcessId), p.Name.lower()) for p in wmi.ExecQuery(
            "SELECT ProcessId,ParentProcessId,Name FROM Win32_Process WHERE "
            "Name='pip-desktop.exe' OR Name='msedgewebview2.exe'")]
        owned = {pid, *handles}
        while True:
            descendants = {p for p, parent, _ in rows if parent in owned}
            if descendants <= owned:
                break
            owned.update(descendants)
        for p, _, name in rows:
            if p in owned and p not in handles:
                try:
                    handles[p] = win32api.OpenProcess(0x1000, False, p)
                except win32api.error as exc:
                    if exc.winerror == 87:  # the child exited before lookup
                        continue
                    raise
                names[p] = name

    try:
        time.sleep(10)
        discover()
        if pid not in handles or "msedgewebview2.exe" not in names.values():
            raise AssertionError("Both Pip and its own WebView2 runtime are required for the idle sample")
        foreground_observed = foreground()
        initial = {p: cpu_ticks(h) for p, h in handles.items()}
        started = time.perf_counter()
        for _ in range(12):
            time.sleep(5)
            discover()
            foreground_observed = foreground() and foreground_observed
        seconds = time.perf_counter() - started
        ticks = sum(cpu_ticks(h) - initial.get(p, 0) for p, h in handles.items())
        write_sample(evidence, "idle", {"seconds": round(seconds, 3), "warmup_seconds": 10,
                     "processes_observed": list(names.values()), "sample_interval_seconds": 5,
                     "foreground_at_each_sample": foreground_observed,
                     "percent_of_one_core": ticks / 10_000_000 / seconds * 100,
                     "measurement": "Desk with focus complete; process and sampled WebView2 descendants"})
    finally:
        for handle in handles.values():
            handle.Close()
