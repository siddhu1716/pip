import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { CommandVoice } from "./CommandVoice";
import { errorMessage } from "./library";

const names = {
  codex: "Codex",
  claude: "Claude Code",
  copilot: "Copilot CLI",
  vsCode: "Copilot in VS Code",
} as const;
const labels = {
  unknown: "Status unavailable",
  working: "Working",
  needsInput: "Needs your input",
  turnFinished: "Turn finished",
  taskComplete: "Task complete",
  interrupted: "Interrupted",
  failed: "Failed",
  idle: "Ready for input",
} as const;
type Source = keyof typeof names;
type Row = {
  source: Source;
  also_seen_in?: Source;
  id: string;
  title: string;
  project: string;
  at: number;
  status: keyof typeof labels;
};
type Snapshot = {
  available: boolean;
  whisper_available?: boolean;
  enabled: Source[];
  hooks?: Source[];
  rows: Row[];
  notices: string[];
};
type Filter = { attention: boolean; providers?: Source[]; term?: string };

const relativeTime = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
const observationClock = new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeStyle: "short"});
function ObservationTime({ at }: { at: number }) {
  const date = new Date(at * 1000);
  if (!at || !Number.isFinite(date.getTime())) return <span>Observation time unavailable</span>;
  return <time dateTime={date.toISOString()} title={observationClock.format(date)}>{observedAt(at)}</time>;
}
function observedAt(seconds: number) {
  const age = Math.max(0, Math.floor(Date.now() / 1000) - seconds);
  if (age < 60) return "Last observed just now";
  if (age < 3600) return "Last observed " + relativeTime.format(-Math.floor(age / 60), "minute");
  if (age < 86400) return "Last observed " + relativeTime.format(-Math.floor(age / 3600), "hour");
  return "Last observed " + relativeTime.format(-Math.floor(age / 86400), "day");
}

function sessionRows(rows: Row[], filter: Filter): Row[] {
  return rows.flatMap(row => {
    if (filter.attention && row.status !== "needsInput") return [];
    if (filter.term && !(row.title + " " + row.project).toLowerCase().includes(filter.term)) return [];
    if (!filter.providers?.length || filter.providers.includes(row.source)) return [row];
    if (row.also_seen_in && filter.providers.includes(row.also_seen_in)) {
      return [{ ...row, source: row.also_seen_in, also_seen_in: row.source }];
    }
    return [];
  });
}

function asksForAttention(words: string) {
  // Require a status question about the user's coding work. Words such as
  // "permission" also occur in instructions and questions about other people.
  const status = /^(?:who|which|what|is|are|has|have|did|do|does(?:n['’]t)?|any|show|list|check|sessions?|open|resume)\b/.test(words);
  const coding = /\b(?:sessions?|agents?|assistants?|chats?|threads?|codex|claude|copilot)\b/.test(words);
  const unspecified = /^(?:who(?:'s| is)?|what(?:'s| is)?|is (?:anyone|anything))\s+(?:waiting|blocked|needs?)\b/.test(words);
  if (!status || !(coding || unspecified)) return false;
  return /\bneeds? (?:me|(?:my )?(?:input|attention|approval)|(?:a|my) decision)\b/.test(words)
    || /\b(?:has|have) a question for me\b|\bask(?:ed)? me (?:to (?:confirm|choose|decide|approve)|for (?:permission|input))\b/.test(words)
    || /\b(?:waiting|blocked) (?:on|for|until) (?:me|my|i|approval|input|permission)\b/.test(words);
}

function sessionProviders(words: string): Source[] {
  const providers: Source[] = [];
  if (/\bcodex\b/.test(words)) providers.push("codex");
  if (/\bclaude\b/.test(words)) providers.push("claude");
  if (/\bcopilot\b/.test(words)) {
    const editor = /\bvs code\b/.test(words);
    const cli = /\bcopilot cli\b/.test(words);
    if (cli || !editor) providers.push("copilot");
    if (editor || !cli) providers.push("vsCode");
  }
  return providers;
}

export function Commands() {
  const commandField = useRef<HTMLInputElement>(null);
  const [data, setData] = useState<Snapshot | null>(null),
    [hasCommand, setHasCommand] = useState(false),
    [reply, setReply] = useState("");
  const [filter, setFilter] = useState<Filter>({ attention: false }),
    [busy, setBusy] = useState(false);
  const [speak, setSpeak] = useState(false);
  const [recognizer, setRecognizer] = useState(
    () => localStorage.getItem("pip-command-speech") ?? "auto",
  );
  const [installing, setInstalling] = useState(false);
  const whisper =
    recognizer === "whisper" ||
    (recognizer === "auto" && !!data?.whisper_available);
  const playback = useRef<AudioContext | null>(null),
    replyVersion = useRef(0);
  const audioSource = useRef<AudioBufferSourceNode | null>(null);
  const live = useRef(true),
    revision = useRef(0),
    refreshing = useRef(false);
  const questionVersion = useRef(0);
  const [selected, setSelected] = useState<Row | null>(null);
  const [localModel, setLocalModel] = useState(
    () => localStorage.getItem("pip-session-router") === "on",
  );
  const [aliases, setAliases] = useState<Record<string, string>>(() => {
    try {
      const value = JSON.parse(
        localStorage.getItem("pip-app-shortcuts") ?? "{}",
      );
      return Object.fromEntries(
        Object.entries(value).filter(
          ([k, v]) =>
            k.length <= 100 && typeof v === "string" && v.length <= 100,
        ),
      ) as Record<string, string>;
    } catch {
      return {};
    }
  });
  function saveAliases(value: Record<string, string>) {
    localStorage.setItem("pip-app-shortcuts", JSON.stringify(value));
    setAliases(value);
  }
  function report(message: string) {
    setReply(message);
    if (speak && playback.current) {
      const token = ++replyVersion.current,
        context = playback.current;
      audioSource.current?.stop();
      audioSource.current = null;
      void invoke<ArrayBuffer>("synthesize_reply", { text: message })
        .then((bytes) => context.decodeAudioData(bytes))
        .then((buffer) => {
          if (token !== replyVersion.current || !live.current) return;
          const src = context.createBufferSource();
          src.buffer = buffer;
          src.connect(context.destination);
          audioSource.current = src;
          src.onended = () => {
            if (audioSource.current === src) audioSource.current = null;
            src.disconnect();
          };
          src.start();
        })
        .catch(() => {
          if (token === replyVersion.current && live.current)
            setReply(message + " (Local voice unavailable.)");
        });
    }
  }
  async function refresh(force = false) {
    if (refreshing.current || document.hidden) return;
    const token = revision.current;
    refreshing.current = true;
    try {
      const result = await invoke<Snapshot>("refresh_sessions", { force });
      if (live.current && revision.current === token) setData(result);
    } catch (e) {
      if (live.current)
        setReply(errorMessage(e, "Couldn’t refresh the provider list."));
    } finally {
      refreshing.current = false;
    }
  }
  useEffect(() => {
    live.current = true;
    void invoke<Snapshot>("session_state")
      .then((result) => {
        if (live.current) {
          setData(result);
          if (result.enabled.length) void refresh();
        }
      })
      .catch((e) => {
        if (live.current)
          setReply(errorMessage(e, "Open Pip Desk to use commands."));
      });
    return () => {
      live.current = false;
      revision.current++;
      replyVersion.current++;
      if (playback.current) void playback.current.close();
      playback.current = null;
    };
  }, []);
  const tracking = !!data?.enabled.length,
    hooked = !!data?.hooks?.length;
  useEffect(() => {
    if (!tracking) return;
    const timer = setInterval(() => void refresh(), 30000);
    const events = hooked
      ? setInterval(() => {
          if (document.hidden || refreshing.current) return;
          const token = revision.current;
          void invoke<Snapshot>("session_state")
            .then((next) => {
              if (live.current && token === revision.current) setData(next);
            })
            .catch(() => {});
        }, 3000)
      : undefined;
    return () => {
      clearInterval(timer);
      clearInterval(events);
    };
  }, [tracking, hooked]);
  async function enable(source: Source, on: boolean) {
    questionVersion.current++;
    setBusy(true);
    revision.current++;
    try {
      const result = await invoke<Snapshot>("enable_session_source", {
        source,
        enabled: on,
      });
      setData(result);
      if (on) await refresh();
    } catch (e) {
      setReply(errorMessage(e, "Couldn’t change provider access."));
    } finally {
      setBusy(false);
    }
  }
  async function reopen(row: Row) {
    questionVersion.current++;
    try {
      report(
        await invoke<string>("reopen_session", {
          source: row.source,
          id: row.id,
        }),
      );
    } catch (e) {
      report(errorMessage(e, "Couldn’t reopen this session."));
    }
  }
  async function showSessions(next: Filter, opening = false, referToSelection = false) {
    setFilter(next);
    const rows = sessionRows(data?.rows ?? [], next);
    if (opening) {
      let choice = rows.length === 1 ? rows[0] : null;
      if (referToSelection && selected &&
          (!next.providers?.length || next.providers.includes(selected.source))) {
        const stillVisible = rows.some(r => r.id === selected.id &&
          (r.source === selected.source || r.also_seen_in === selected.source));
        if (stillVisible) choice = selected;
      }
      if (choice) {
        await reopen(choice);
        return;
      }
    }
    if (!rows.length) {
      setSelected(null);
      if (data && next.providers?.length && !next.providers.some(p => data.enabled.includes(p))) {
        const requested = next.providers.map(p => names[p]).join(" or ");
        report("Enable " + requested + " to see " + (next.providers.length === 1 ? "its" : "their") + " sessions.");
        return;
      }
      report(
        data?.enabled.length
          ? "No matching recorded sessions."
          : "Enable a provider to see its sessions.",
      );
      return;
    }
    if (rows.length === 1) {
      setSelected(rows[0]);
      report(rows[0].title + " · " + labels[rows[0].status]);
    } else
      report(
        opening
          ? "Which project? Choose a session below."
          : rows.length + " matching sessions.",
      );
  }
  async function ask(input: string) {
    const version = ++questionVersion.current;
    if (commandField.current) commandField.current.value = input;
    setHasCommand(Boolean(input.trim()));
    let words = input
      .trim()
      .toLowerCase()
      .replace(/\bco[ -]pilot\b/g, "copilot")
      .replace(/^(?:hey )?pip[, ]+/, "")
      .replace(/^(?:(?:can|could|would) you )?(?:please )?/, "")
      .replace(/[?.!]+$/, "");
    if (!words) return;
    const teach = words.match(
      /^when i say (.{1,100}?),\s*open ([\p{L}\p{N} ._-]{1,100})$/u,
    );
    if (teach) {
      saveAliases({ ...aliases, [teach[1]]: teach[2] });
      report("Saved your shortcut.");
      return;
    }
    if (Object.hasOwn(aliases, words)) words = "open " + aliases[words];
    if (/^(?:open|show) (?:my |the |this )?project folder$/.test(words)) {
      const candidates = (data?.rows ?? []).filter((r) => r.project);
      const row =
        selected ??
        (new Set(candidates.map((r) => r.project)).size === 1
          ? candidates[0]
          : undefined);
      if (!row) {
        report("Choose a project folder from a session below.");
        return;
      }
      try {
        report(
          await invoke<string>("open_session_project", {
            source: row.source,
            id: row.id,
          }),
        );
      } catch (e) {
        report(errorMessage(e, "Folder unavailable."));
      }
      return;
    }
    const providers = sessionProviders(words);
    const attention = asksForAttention(words);
    if (attention || /\bsessions?\b|\b(done|finished|completed)\b/.test(words)) {
      // "for me" and "for my approval" describe the question, not a project.
      const projectPattern = attention
        ? /\b(?:with|for) (?!me\b|(?:my )?(?:approval|input|decision|attention|permission)\b)(.+)$/
        : /\b(?:with|for) (.+)$/;
      const term =
        words.match(/\b(?:called|named) (.+)$/)?.[1] ??
        words.match(projectPattern)?.[1] ??
        (!attention ? words.match(/\bsession (?!done\b|finished\b|complete\b)(.+)$/)?.[1] : undefined);
      const next = {
        providers,
        term,
        attention,
      };
      await showSessions(next, /^(open|resume)\b/.test(words) && !/sessions$/.test(words), /\bthat\b/.test(words));
      return;
    }
    const app = words.match(/^(?:open|launch|start) (?:my |the )?(.+)$/);
    if (app) {
      try {
        report(await invoke<string>("launch_app", { name: app[1] }));
      } catch (e) {
        report(errorMessage(e, "Couldn’t open the app."));
      }
      return;
    }
    if (localModel) {
      try {
        const route = await invoke<string>("classify_session_question", {
          question: input,
        });
        if (!live.current || version !== questionVersion.current) return;
        if (route === "attention" || route === "sessions") {
          await showSessions({ attention: route === "attention", providers });
          return;
        }
      } catch (e) {
        if (live.current && version === questionVersion.current)
          report(errorMessage(e, "Local model unavailable."));
        return;
      }
    }
    report("Try “open VS Code” or “which sessions need me?”");
  }
  const rows = sessionRows(data?.rows ?? [], filter);
  return (
    <section className="commands-panel">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(commandField.current?.value ?? "");
        }}
      >
        <label htmlFor="pip-command">Ask Pip</label>
        <div className="command-input">
          <input
            id="pip-command"
            ref={commandField}
            onChange={(e) => setHasCommand(Boolean(e.target.value.trim()))}
            placeholder="Open VS Code"
            maxLength={220}
          />
          <button className="save-button" disabled={!hasCommand}>
            Ask
          </button>
          {data?.available && (
            <CommandVoice
              whisper={whisper}
              submit={(words) => void ask(words)}
              message={report}
            />
          )}
        </div>
        {data?.available && (
          <label className="source-choice">
            <input
              type="checkbox"
              checked={speak}
              onChange={(e) => {
                const on = e.target.checked;
                setSpeak(on);
                replyVersion.current++;
                if (on) {
                  playback.current ??= new AudioContext();
                  void playback.current.resume();
                } else {
                  audioSource.current?.stop();
                  audioSource.current = null;
                }
              }}
            />
            Read replies aloud with a local voice
          </label>
        )}
      </form>
      <p role="status" className="feedback">
        {reply}
      </p>
      <details>
        <summary>Command preferences</summary>
        <label>
          Speech recognition{" "}
          <select
            value={recognizer}
            onChange={(e) => {
              setRecognizer(e.target.value);
              localStorage.setItem("pip-command-speech", e.target.value);
            }}
          >
            <option value="auto">
              Automatic ·{" "}
              {data?.whisper_available ? "English Whisper" : "Windows speech"}
            </option>
            <option value="system">Windows speech</option>
            <option value="whisper" disabled={!data?.whisper_available}>
              English Whisper pack
            </option>
          </select>
        </label>
        {data?.available && !data.whisper_available && (
          <button
            className="choose-button"
            disabled={installing}
            onClick={async () => {
              setInstalling(true);
              setReply("Downloading and verifying the English speech pack…");
              try {
                await invoke("install_command_speech");
                setData(await invoke<Snapshot>("session_state"));
                setReply("English speech is ready on this PC.");
              } catch (e) {
                setReply(
                  errorMessage(e, "Couldn’t download the English speech pack."),
                );
              } finally {
                setInstalling(false);
              }
            }}
          >
            {installing
              ? "Installing speech…"
              : "Download English speech · 104 MB"}
          </button>
        )}
        <label className="source-choice">
          <input
            type="checkbox"
            checked={localModel}
            onChange={(e) => {
              questionVersion.current++;
              setLocalModel(e.target.checked);
              localStorage.setItem(
                "pip-session-router",
                e.target.checked ? "on" : "off",
              );
            }}
          />
          Use my installed local router for unfamiliar session questions
        </label>
        <p>Teach a shortcut by typing “when I say my editor, open VS Code”.</p>
        {Object.entries(aliases).map(([phrase, target]) => (
          <p key={phrase}>
            {phrase} → {target}{" "}
            <button
              className="choose-button"
              onClick={() => {
                const copy = { ...aliases };
                delete copy[phrase];
                saveAliases(copy);
              }}
            >
              Forget shortcut
            </button>
          </p>
        ))}
      </details>
      <fieldset disabled={busy || !data?.available}>
        <legend>Track sessions on this PC</legend>
        <p>
          Enable the providers you use. Pip keeps their titles, projects and
          last recorded status locally.
        </p>
        <div className="sources">
          {(Object.keys(names) as Source[]).map((s) => (
            <label className="source-choice" key={s}>
              <input
                type="checkbox"
                checked={data?.enabled.includes(s) ?? false}
                onChange={(e) => void enable(s, e.target.checked)}
              />
              {names[s]}
            </label>
          ))}
        </div>
      </fieldset>
      {data?.enabled.some((s) => s !== "codex") && (
        <details>
          <summary>Live provider events</summary>
          <p>
            Install a local status hook in your provider’s settings. New
            sessions can report when they need input.
          </p>
          {data.enabled
            .filter((s) => s !== "codex")
            .map((source) => (
              <label className="source-choice" key={source}>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={data.hooks?.includes(source) ?? false}
                  onChange={async (e) => {
                    const enabled = e.target.checked;
                    setBusy(true);
                    revision.current++;
                    try {
                      setData(
                        await invoke<Snapshot>("enable_session_hooks", {
                          source,
                          enabled,
                        }),
                      );
                    } catch (error) {
                      report(
                        errorMessage(
                          error,
                          "Couldn’t change the provider hook.",
                        ),
                      );
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
                {names[source]}
              </label>
            ))}
        </details>
      )}
      {data && !data.available && (
        <p>Windows session discovery is available on a Windows PC.</p>
      )}
      {data?.notices.map((n) => (
        <p className="feedback" key={n}>
          {n}
        </p>
      ))}
      <div className="section-heading">
        <h2>Coding sessions</h2>
        <button
          className="choose-button"
          onClick={() => {
            questionVersion.current++;
            setFilter({ attention: false });
            void refresh(true);
          }}
        >
          Show all and refresh
        </button>
      </div>
      {!rows.length && (
        <p>
          {data?.enabled.length
            ? "No matching sessions."
            : "Choose a provider to see sessions."}
        </p>
      )}
      {rows.map((r) => (
        <article className="result" key={r.source + r.id}>
          <div className="result-top">
            <span className="project-tag">{labels[r.status]}</span>
            <span>{names[r.source]}</span>
          </div>
          <h3>{r.title}</h3>
          <p>{r.project || "Project unavailable"}</p>
          <div className="result-actions">
            <ObservationTime at={r.at} />
            {r.project && (
              <button
                onClick={() => {
                  setSelected(r);
                  void invoke<string>("open_session_project", {
                    source: r.source,
                    id: r.id,
                  }).then(report, (e) =>
                    report(errorMessage(e, "Folder unavailable.")),
                  );
                }}
              >
                Open folder
              </button>
            )}
            <button
              onClick={() => {
                setSelected(r);
                void reopen(r);
              }}
            >
              Open session
            </button>
          </div>
        </article>
      ))}
    </section>
  );
}
