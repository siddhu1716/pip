# Overnight Windows endurance checks

From 01:38 to 09:38 IST on December 3, 2026, Pip exercised phone capture, lookup from a second paired phone, project recall, focus approval and robot reconnection on the laptop. Synthetic inputs went through local authenticated HTTPS. Four staggered runs shared part of the observation window. The test laptop stayed plugged in.

| Windows build | Observed hours | Completed cycles | Restarts | Forced stops | Phone saves on disk |
| --- | ---: | ---: | ---: | ---: | ---: |
| v0.4.4 original | 2.00 | 24 | 2 | 0 | 25 |
| v0.4.6 recovered library | 5.96 | 73 | 7 | 0 | 97 |
| v0.4.6 separate process | 6.70 | 82 | 14 | 7 | 82 |
| v0.4.7 separate process | 5.59 | 69 | 12 | 6 | 69 |
| v0.4.8 separate process | 4.54 | 56 | 10 | 5 | 56 |

The v0.4.4 desktop timed out searching after its second hourly reopen. Its first 24 cycles had passed. The save from the interrupted cycle was already durable, giving 25 recoverable saves. A SQLite backup was opened with v0.4.6 and the interrupted cycle was retried. The recovered session continued through cycle 96. The separate process tests also terminated and restarted only their disposable desktop host.

After shutdown, all five profiles passed SQLite integrity and foreign-key checks. Every saved record had phone provenance. None of the test profiles contained a retained WAV. Counts from the original and recovered profiles overlap. The measurements cover different builds and overlapping runtimes.

The v0.4.9 Windows download went through its own 62-test suite and separate save, search and local-vision journeys during the observation. The real microphone check missed both wake phrases. Physical iPhone trust, ESP32 radio and peripherals, and live Gmail authorization remain open.

[Per-run timings, restarts and on-disk results](overnight-windows-2026-12-03.json) · [Windows download checks](../acceptance.md#v049-windows-download) · [Wake measurements](../wake-validation.md)

## Idle desktop pet on the v0.4.9 download

The floating pet stayed open for 90.1 minutes on a separate Windows desktop with a temporary profile. From the pet menu we paused capture for 15 minutes and let it expire. The pet and desk showed the same privacy state in all 181 observations. The wake listener and microphone stayed off. The process attempted zero external socket connections and added zero journal events. The profile contained zero WAV files.

After the first minute, the pet process used 6.20% of one CPU core averaged over the remainder of the test. Its working set ranged from 75.1 to 77.0 MiB. GDI objects ranged from 236 to 236 and USER objects from 95 to 97. The measurement excludes separate inference services. [Idle samples and resource ranges](v049-idle-windows.json)
