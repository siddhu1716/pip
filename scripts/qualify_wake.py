"""Benchmark the actual Pip listener with file input or labelled playback through a physical microphone."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import msvcrt
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import wave
import winsound


LISTENER = Path(__file__).resolve().parents[1] / "wake_listener.ps1"
sys.path.insert(0,str(LISTENER.parent))
import wake_keyword
COMMAND = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
           "Bypass", "-File", str(LISTENER), "-WakeOnly"]


def physical_trial(path, duration, expected_device, neural, wake_filter=wake_keyword.STANDARD):
    command = [sys.executable,str(LISTENER.with_name("wake_keyword.py")),"--owner",str(os.getpid()),
               "--mode",wake_filter] if neural else COMMAND
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8", stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    events = queue.Queue()

    def reader():
        try:
            with proc.stdout as output:
                for line in output:
                    events.put((time.monotonic(),json.loads(line)))
        finally:
            events.put((time.monotonic(),{"event":"eof"}))

    threading.Thread(target=reader,daemon=True).start()
    try:
        _, ready = events.get(timeout=20)
        if ready["event"]!="ready" or not ready.get("text"):
            raise RuntimeError("Windows speech could not identify the active microphone.")
        device = ready["text"]
        if device != expected_device:
            raise RuntimeError("The default speech input changed. Select the intended microphone and resume.")
        start = time.monotonic()
        winsound.PlaySound(str(path),winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        try:
            stamp,event = events.get(timeout=duration+2)
        except queue.Empty:
            return False, duration, None
        if event["event"]!="wake":
            raise RuntimeError("The wake listener stopped before the trial completed.")
        elapsed = stamp-start
        return True,min(elapsed,duration),elapsed
    finally:
        winsound.PlaySound(None,0)
        if proc.poll() is None:
            proc.terminate()
        proc.wait()


def physical_input():
    # Read SAPI's resolved input token without starting recording.
    command = """
$c=New-Object -ComObject SAPI.SpObjectTokenCategory
$c.SetId('HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\AudioInput',$false)
$t=New-Object -ComObject SAPI.SpObjectToken
$t.SetId($c.Default,'',$false)
$t.Id
"""
    result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                            capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    device = result.stdout.decode().strip()
    if not device or device.endswith("\\"):
        raise RuntimeError("Select a default speech input in Windows.")
    return device


def file_trial(path, duration):
    run = subprocess.run([*COMMAND,"-WakeWave",str(path)],capture_output=True,encoding="utf-8",
                         check=True,timeout=max(30,duration*2+10),creationflags=subprocess.CREATE_NO_WINDOW)
    events = [json.loads(line)["event"] for line in run.stdout.splitlines()]
    if events not in (["ready","wake"],["ready","missed"]):
        raise RuntimeError(f"Listener did not classify {path.name}: {events}")
    return events[-1]=="wake",duration,None


def read_manifest(path):
    with path.open(encoding="utf-8-sig",newline="") as handle:
        items = list(csv.DictReader(handle))
    if not items:
        raise ValueError("The manifest must contain labelled trials.")
    ids = set()
    for item in items:
        ident = item["id"]
        if not ident or ident in ids or item["expected"] not in ("wake","noise"):
            raise ValueError("Each trial needs a unique ID and an expected wake or noise label.")
        ids.add(ident)
        wav = path.parent/item["file"]
        with wave.open(str(wav),"rb") as src:
            duration = src.getnframes()/src.getframerate()
        end = float(item["wake_end_ms"] or 0)/1000
        onset = float(item.get("wake_start_ms") or 0)/1000
        if duration<=0 or (item["expected"]=="wake" and not 0<=onset<end<=duration):
            raise ValueError(f"Check duration and wake_end_ms for {ident}.")
        checksum = hashlib.sha256(wav.read_bytes()).hexdigest()
        if item.get("sha256") and checksum!=item["sha256"]:
            raise ValueError(f"Audio checksum does not match for {ident}.")
        item.update(path=wav,duration=duration,start=onset,end=end,sha256=checksum)
    return items


def summarize(rows):
    positives = [r for r in rows if r["positive"]]
    negatives = [r for r in rows if not r["positive"]]
    physical = bool(rows and rows[0]["mode"]=="microphone")
    latencies = sorted(r["latency_ms"] for r in positives if r["latency_ms"] is not None)
    exposure = sum(r["exposure_s"] for r in negatives)
    false = sum(r["detected"] for r in negatives)
    return {"mode":"microphone" if physical else "file", "positive_trials":len(positives),"negative_trials":len(negatives),
            "microphone_count":len({r["input_device"] for r in rows}) if physical else 0,
            "true_detection_rate":sum(r["detected"] for r in positives)/len(positives) if positives else None,
            "false_activations":false,"early_positive_clip_activations":sum(r.get("early_activation",False) for r in positives),
            "negative_hours":exposure/3600,
            "false_wakes_per_hour":3600*false/exposure if physical and exposure else None,
            "p95_trigger_ms_from_end":latencies[math.ceil(.95*len(latencies))-1] if latencies else None}


def run(args):
    if args.mode=="microphone" and args.jobs!=1:
        raise ValueError("Use one playback at a time for physical testing.")
    items = read_manifest(args.manifest)
    neural = wake_keyword.installed() if args.engine=="auto" else args.engine=="keyword"
    wake_filter = getattr(args, "wake_filter", wake_keyword.STANDARD)
    if wake_filter == wake_keyword.CAREFUL and not neural:
        raise ValueError("The Careful filter requires the local keyword engine.")
    if neural and not wake_keyword.installed():
        raise ValueError("Run scripts/setup_wake.py and install the desktop requirements first.")
    device = "file"
    if args.mode=="microphone":
        if neural:
            import soundcard
            device = soundcard.default_microphone().id
        else:
            device = physical_input()
    if neural:
        from importlib.metadata import version
        digest=hashlib.sha256(version("sherpa-onnx").encode())
        digest.update(wake_filter.encode())
        for source in [Path(wake_keyword.__file__),wake_keyword.KEYWORDS]:
            digest.update(source.read_bytes().replace(b"\r\n",b"\n"))
        for name in wake_keyword.FILES:
            digest.update((wake_keyword.MODEL_DIR/name).read_bytes())
        signature=digest.hexdigest()
    else:
        signature = hashlib.sha256(LISTENER.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
    workers=threading.local()
    with args.results.open("a+",encoding="utf-8") as output:
        output.seek(0)
        try:
            msvcrt.locking(output.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as error:
            raise ValueError("Another benchmark is writing this results file.") from error
        rows = [json.loads(line) for line in output if line.strip()]
        if any(r.get("mode")!=args.mode or r.get("listener_sha256")!=signature for r in rows):
            raise ValueError("Choose a separate results file for each listener version and input mode.")
        indexed = {item["id"]:item for item in items}
        seen = set()
        for row in rows:
            item = indexed.get(row["id"])
            key = (row["input_device"],row["id"])
            if (not item or row["sha256"]!=item["sha256"] or row["positive"]!=(item["expected"]=="wake") or
                row.get("wake_end_ms")!=round(item["end"]*1000,2) or row.get("wake_start_ms",0)!=round(item["start"]*1000,2)
                or key in seen):
                raise ValueError("Existing results do not match this manifest. Use a new results file.")
            seen.add(key)

        def measure(item):
            path, duration = item["path"],item["duration"]
            if args.mode=="file" and neural:
                if not hasattr(workers,"model"):
                    workers.model=wake_keyword.load_model(wake_filter)
                when=wake_keyword.check_file(workers.model,path,wake_filter)
                detected,exposure=when is not None,duration
            elif args.mode=="file":
                detected,exposure,when = file_trial(path,duration)
            else:
                detected,exposure,when = physical_trial(path,duration,device,neural,wake_filter)
            positive = item["expected"]=="wake"
            early = bool(positive and when is not None and when<item["start"])
            return dict(mode=args.mode,engine="keyword" if neural else "windows",wake_filter=wake_filter if neural else None,
                        listener_sha256=signature,input_device=device,mic=args.mic or "",
                        id=item["id"],sha256=item["sha256"],positive=positive,category=item.get("category",""),
                        detected=detected and not early,early_activation=early,exposure_s=exposure,
                        wake_start_ms=round(item["start"]*1000,2),wake_end_ms=round(item["end"]*1000,2),
                        latency_ms=round(1000*(when-item["end"]),2) if args.mode=="microphone" and positive and when is not None and not early else None,
                        file_decision_ms=round(1000*when,2) if args.mode=="file" and when is not None else None,
                        tested_at=datetime.now(timezone.utc).isoformat())

        todo = [item for item in items if (device,item["id"]) not in seen]
        def save(completed):
            for row in completed:
                output.write(json.dumps(row)+"\n")
                output.flush()
                rows.append(row)
        if args.jobs==1:
            save(map(measure,todo))
        else:
            pool=ThreadPoolExecutor(max_workers=args.jobs)
            try:
                save(pool.map(measure,todo))
            finally:
                pool.shutdown(wait=True,cancel_futures=True)
    return summarize(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path,help="CSV columns: id,file,expected,wake_end_ms")
    parser.add_argument("--mode",choices=("microphone","file"),default="microphone")
    parser.add_argument("--engine",choices=("auto","keyword","windows"),default="auto")
    parser.add_argument("--wake-filter",choices=wake_keyword.MODES,default=wake_keyword.STANDARD)
    parser.add_argument("--mic",help="Optional display label for a physical microphone. The SAPI ID identifies it.")
    parser.add_argument("--results",type=Path,required=True)
    parser.add_argument("--jobs",type=int,choices=range(1,9),default=1,help="File-only parallelism, up to 8")
    print(json.dumps(run(parser.parse_args()),indent=2))
