# Pip desktop foundation
Baseline: Windows release v0.3.0, e8f821f. Start Pip.cmd launches buddy.py. Tk owns the UI. Background workers deliver results through App.events. SavedItems and Journal share a per-profile SQLite database. Copied media is stored under saved-media. The database, original files, journal Markdown and user-created exports can contain personal information.

| Entry point | Local path through the app | Boundary |
| --- | --- | --- |
| Save a link, note, photo or video | SavesPanel or phone receiver → SavedItems → SQLite and original file | The explicit capture can be searched immediately. Windows OCR and media_context enrich supported content. Public link preview makes an HTTP request. |
| Ask a visual question | DesktopPet → screen_region → PocketChat → App.ask_model | A single selected crop accompanies one question. The local model is served by llama.cpp on loopback. OpenAI is an optional external destination. |
| Wake and ask | WakeListener → Windows System.Speech → spoken_question → Piper or Windows TTS | The microphone is off until enabled. Recorded playback alone cannot establish live sensitivity. |
| Connect Gmail | InboxView → read-only OAuth → mail_brief → locally cached summary | A real, authorized account is required for a live briefing. |
| Connect a phone or board | devices.phone_bridge / wearable_link → local project and saves | v0.3.0 used one shared URL secret for the private LAN. The virtual StickS3 sends through the real focus and capture handlers. |

The baseline measured 26/50 correct sources in the top five, MRR 0.361 and p95 search 40.8 ms on 200 synthetic notes. The desktop used 192.2 MiB working set and 7.2% of one core in a 30-second idle sample, excluding llama-server. Both live acoustic wake attempts missed. Priorities are artefact control, paraphrase retrieval and individual device credentials.

Run the desktop suite with `python -m unittest discover -s tests` on Windows. Use isolated `DESKBUDDY_DATA_DIR` profiles for acceptance testing. Back up a legacy fixture with SQLite's backup API before exercising migrations. Physical devices, live OAuth and microphone qualification have separate acceptance results.

## Where a save travels

```mermaid
flowchart LR
    phone["Paired phone browser"] -->|HTTPS| receiver["Private device receiver"]
    robot["Paired robot simulator"] <-->|HTTPS| receiver
    receiver -->|Explicit save and reason| library["Saved items and media originals"]
    desk["Sprout and the Windows desk"] -->|Explicit save| library
    desk -->|Project and next step| journal["Project checkpoints"]
    library --> db[("Local SQLite profile")]
    journal --> db
    db -->|Keyword hits and stored vectors| search["Local search and reranking"]
    search -->|Original, reason and provenance| desk
    desk -->|Selected question or crop| local["Local model on loopback"]
    desk -->|Question and explicitly selected context| preview["Online payload preview"]
    preview -->|User chooses Send| provider["Online provider"]
```

`saved_items.py` deduplicates explicit saves and records where they came from. `retrieval.py` and `local_rerank.py` rank them. `memory.py` versions project checkpoints. `memory_archive.py` exports the saved library with its originals and removes an individual save from the local store. The journal, Gmail cache, device identities and model downloads have separate lifetimes. [Memory records](memory-schema.md) · [Data boundaries](threat-model.md)

Two phone receivers coexist. The HTTPS controller pairs each browser or robot separately. The earlier HTTP receiver still serves published native mobile previews and existing iPhone Shortcuts. A focus intent reaches the laptop through either path. Device-side app blocking requires separate phone capabilities. [Device setup](../COMPANION.md)

## Regression coverage since v0.3.0

The published v0.4.7 suite retained all 26 original test names and passed 51 tests in total. Four original test files changed. The board and pocket-chat fixtures now supply consent when exercising online-provider paths. The board fixture also checks the cancellable transcription argument. The phone fixture added source-isolation assertions, and the wake-and-circle suite added a test that pauses or excludes a window mid-selection. Separate tests open the actual cloud-preview UI and check its local-cancel path. [Windows acceptance](acceptance.md) · [Windows release check](https://github.com/siddhu1716/pip/actions/runs/46984993796)
