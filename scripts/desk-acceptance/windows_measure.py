"""Native-process measurements for the disposable, installed Windows Desk."""
import ctypes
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


def measure_search(desk, search, legacy, evidence):
    uia = IUIA().iuia
    root = desk.element_info.element
    samples = []
    for query, wanted in legacy.queries:
        # Trim presentation whitespace in the truncated legacy title. The
        # stored title includes its unique source ID, absent from the query.
        condition = uia.CreatePropertyConditionEx(30005, wanted.strip(), 2)  # Name, MatchSubstring
        started = time.perf_counter()
        search.iface_value.SetValue(query)
        while True:
            if root.FindFirst(4, condition):  # TreeScope_Descendants
                break
            if time.perf_counter() - started > 15:
                raise AssertionError(f"Search {query!r} did not expose its expected result {wanted!r}")
            time.sleep(.015)
        samples.append({"query": query, "expected": wanted, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
    timings = sorted(row["latency_ms"] for row in samples)
    write_sample(evidence, "search", {
        "imported_items": 200, "separately_saved_screenshots": 1, "queries": len(samples),
        "mode": "everyday library, literal project, component and decision phrases",
        "measurement": "UI Automation value replacement to expected accessible result; includes automation overhead",
        "median_ms": statistics.median(timings), "p95_ms": timings[math.ceil(.95 * len(timings)) - 1],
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
        initial = {p: cpu_ticks(h) for p, h in handles.items()}
        started = time.perf_counter()
        for _ in range(12):
            time.sleep(5)
            discover()
        seconds = time.perf_counter() - started
        ticks = sum(cpu_ticks(h) - initial.get(p, 0) for p, h in handles.items())
        write_sample(evidence, "idle", {"seconds": round(seconds, 3), "warmup_seconds": 10,
                     "processes_observed": list(names.values()), "sample_interval_seconds": 5,
                     "percent_of_one_core": round(ticks / 10_000_000 / seconds * 100, 3),
                     "measurement": "foreground Desk with focus complete; process and sampled WebView2 descendants"})
    finally:
        for handle in handles.values():
            handle.Close()
