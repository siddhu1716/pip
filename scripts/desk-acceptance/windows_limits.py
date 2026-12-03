"""Evaluate the installed Windows measurements after preserving each raw artifact."""
import json
import math


def check_performance(evidence):
    search = json.loads((evidence / "windows-search.json").read_text(encoding="utf-8"))
    idle = json.loads((evidence / "windows-idle.json").read_text(encoding="utf-8"))
    latency = search["p95_ms"]
    cpu = idle["percent_of_one_core"]
    failures = []
    if search["queries"] != 50 or search["imported_items"] < 200:
        failures.append("The search sample needs all 50 queries and at least 200 imported items.")
    if not math.isfinite(latency) or not 0 <= latency < 500:
        failures.append(f"Installed UI search p95 was {latency:.3f} ms (required <500 ms).")
    if idle.get("foreground_at_each_sample") is not True:
        failures.append("Pip Desk did not own the foreground at every idle observation.")
    if idle["seconds"] < 60 or not math.isfinite(cpu) or not 0 <= cpu < 2:
        failures.append(f"Pip and its WebView2 children used {cpu:.4f}% of one core "
                        f"over {idle['seconds']:.2f}s (required <2% over at least 60s).")
    raw = search["dispatch_to_result_p95_ms"]
    outcome = {"passed": not failures, "search_p95_ms": latency, "dispatch_to_result_p95_ms": raw,
               "idle_percent_of_one_core": cpu,
               "failures": failures}
    (evidence / "windows-performance.json").write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
    if failures:
        raise AssertionError(" ".join(failures))
    print(f"Installed UI input-to-result p95 {latency:.2f} ms, raw dispatch-to-result p95 {raw:.2f} ms, "
          f"idle {cpu:.3f}% of one core.", flush=True)
