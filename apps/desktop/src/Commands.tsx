import { useEffect, useRef, useState } from "react";
import { Channel, invoke } from "@tauri-apps/api/core";
import { ModelNarration, ReplySpeech, takePhrase } from "./replySpeech";
import { CommandVoice } from "./CommandVoice";
import { AssistantSetup } from "./AssistantSetup";
import { readBriefing } from "./briefing";
import { DraftReview, draftRequest, contacts, rememberContact } from "./Draft";
import { nextWhatsAppTurn, type WhatsAppTurn } from "./whatsappVoice";
import type { Draft } from "./Draft";
import { reminderTime, saveDay } from "./Day";
import type { Kind } from "./Day";
import { errorMessage } from "./library";
import { currentLimits, describeLimit, type Limit } from "./usage";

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
  mac_voice?: boolean;
  local_chat?: boolean;
  whisper_available?: boolean;
  enabled: Source[];
  hooks?: Source[];
  rows: Row[];
  notices: string[];
  limits?: Limit[];
  /** Paired phones can answer Claude Code's permission prompts. */
  approvals?: boolean;
};
type Filter = { attention: boolean; providers?: Source[]; term?: string };

const relativeTime = new Intl.RelativeTimeFormat(undefined, {
  numeric: "auto",
});
const observationClock = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});
function ObservationTime({ at }: { at: number }) {
  const date = new Date(at * 1000);
  if (!at || !Number.isFinite(date.getTime()))
    return <span>Observation time unavailable</span>;
  return (
    <time dateTime={date.toISOString()} title={observationClock.format(date)}>
      {observedAt(at)}
    </time>
  );
}
function observedAt(seconds: number) {
  const age = Math.max(0, Math.floor(Date.now() / 1000) - seconds);
  if (age < 60) return "Last observed just now";
  if (age < 3600)
    return (
      "Last observed " + relativeTime.format(-Math.floor(age / 60), "minute")
    );
  if (age < 86400)
    return (
      "Last observed " + relativeTime.format(-Math.floor(age / 3600), "hour")
    );
  return (
    "Last observed " + relativeTime.format(-Math.floor(age / 86400), "day")
  );
}

function sessionRows(rows: Row[], filter: Filter): Row[] {
  return rows.flatMap((row) => {
    if (filter.attention && row.status !== "needsInput") return [];
    if (
      filter.term &&
      !(row.title + " " + row.project).toLowerCase().includes(filter.term)
    )
      return [];
    if (!filter.providers?.length || filter.providers.includes(row.source))
      return [row];
    if (row.also_seen_in && filter.providers.includes(row.also_seen_in)) {
      return [{ ...row, source: row.also_seen_in, also_seen_in: row.source }];
    }
    return [];
  });
}

function asksForAttention(words: string) {
  // Require a status question about the user's coding work. Words such as
  // "permission" also occur in instructions and questions about other people.
  const status =
    /^(?:who|which|what|is|are|has|have|did|do|does(?:n['’]t)?|any|show|list|check|sessions?|open|resume)\b/.test(
      words,
    );
  const coding =
    /\b(?:sessions?|agents?|assistants?|chats?|threads?|codex|claude|copilot)\b/.test(
      words,
    );
  const unspecified =
    /^(?:who(?:'s| is)?|what(?:'s| is)?|is (?:anyone|anything))\s+(?:waiting|blocked|needs?)\b/.test(
      words,
    );
  if (!status || !(coding || unspecified)) return false;
  return (
    /\bneeds? (?:me|(?:my )?(?:input|attention|approval)|(?:a|my) decision)\b/.test(
      words,
    ) ||
    /\b(?:has|have) a question for me\b|\bask(?:ed)? me (?:to (?:confirm|choose|decide|approve)|for (?:permission|input))\b/.test(
      words,
    ) ||
    /\b(?:waiting|blocked) (?:on|for|until) (?:me|my|i|approval|input|permission)\b/.test(
      words,
    )
  );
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

export function Commands({
  children,
  expanded,
  setExpanded,
  openDay,
  openFiles,
  openFocus,
}: {
  children: React.ReactNode;
  expanded: boolean;
  setExpanded: (open: boolean) => void;
  openDay: (draft?: { kind: Kind; title: string }) => void;
  openFiles: (q: string, photos: boolean) => void;
  openFocus: () => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [cloudDefault, setCloudDefault] = useState(
    () => localStorage.getItem("pip-cloud-general") === "on",
  );
  const spokenSessions = useRef<Row[]>([]);
  const [showMatches, setShowMatches] = useState(false);
  function changeCloudDefault(value: boolean) {
    localStorage.setItem("pip-cloud-general", value ? "on" : "off");
    setCloudDefault(value);
  }
  const chatHistory = useRef<[string, string][]>([]);
  const whatsapp = useRef<WhatsAppTurn | null>(null);
  const [language, setLanguage] = useState(
    () => localStorage.getItem("pip-speech-language") ?? "auto",
  );
  const [languages, setLanguages] = useState<string[]>([]);
  const [follow, setFollow] = useState(
    () => localStorage.getItem("pip-follow-up") !== "off",
  );
  const commandField = useRef<HTMLInputElement>(null);
  const [data, setData] = useState<Snapshot | null>(null),
    [hasCommand, setHasCommand] = useState(false),
    [reply, setReply] = useState("");
  const [filter, setFilter] = useState<Filter>({ attention: false }),
    [busy, setBusy] = useState(false);
  const [speak, setSpeak] = useState(false);
  const speechEnabled = useRef(speak);
  speechEnabled.current = speak;
  const [recognizer, setRecognizer] = useState(
    () => localStorage.getItem("pip-command-speech") ?? "auto",
  );
  const [installing, setInstalling] = useState(false);
  const whisper =
    recognizer === "whisper" ||
    (recognizer === "auto" && !!data?.whisper_available);
  const playback = useRef<AudioContext | null>(null);
  const speech = useRef<ReplySpeech | null>(null);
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
  function stopPlayback() {
    speech.current?.stop();
    speech.current = null;
  }
  function beginSpeech(version: number) {
    if (
      !speechEnabled.current ||
      !playback.current ||
      !live.current ||
      version !== questionVersion.current
    )
      return null;
    let voice: SpeechSynthesisVoice | null | undefined;
    if (data?.mac_voice || language !== "auto") {
      const voices =
        window.speechSynthesis?.getVoices().filter((v) => v.localService) ?? [];
      const locale = (
        language === "auto" ? navigator.language : language
      ).toLowerCase();
      voice =
        voices.find((v) => v.lang.toLowerCase() === locale) ??
        voices.find(
          (v) => v.lang.toLowerCase().split("-")[0] === locale.split("-")[0],
        ) ??
        null;
    }
    const current = new ReplySpeech(playback.current, voice, () => {
      if (
        live.current &&
        version === questionVersion.current &&
        speech.current === current
      )
        setReply((text) => text + " (Local voice unavailable.)");
    });
    speech.current = current;
    return current;
  }
  function report(
    message: string,
    version = questionVersion.current,
    phrases = [message],
  ) {
    if (!live.current || questionVersion.current !== version) return;
    stopPlayback();
    setReply(message);
    const current = beginSpeech(version);
    if (current) {
      for (const phrase of phrases) {
        if (phrase.length <= 1200) {
          current.enqueue(phrase);
          continue;
        }
        let rest = phrase;
        while (rest) {
          const part = takePhrase(rest, true);
          current.enqueue(part);
          rest = rest.slice(part.length);
        }
      }
      current.finish();
    }
  }
  async function modelAnswer(
    command: "answer_locally" | "answer_cloud_question",
    args: Record<string, unknown>,
    version: number,
  ) {
    const current = beginSpeech(version);
    const narration = new ModelNarration();
    let received = "",
      settled = false;
    const active = () => live.current && questionVersion.current === version;
    const onDelta = current
      ? new Channel<string>((delta) => {
          if (settled || !active() || speech.current !== current) return;
          received += delta;
          narration.read(received, false, current);
        })
      : undefined;
    try {
      const answer = await invoke<string>(
        command,
        onDelta ? { ...args, onDelta } : args,
      );
      if (active()) {
        setReply(
          answer + (current?.failed ? " (Local voice unavailable.)" : ""),
        );
        if (current && speech.current === current) {
          // The invoke result can arrive before the last IPC channel message.
          narration.read(answer, true, current);
          current.finish();
        }
      }
      return answer;
    } finally {
      settled = true;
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
        if (live.current && result && Array.isArray(result.enabled)) {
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
      stopPlayback();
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
    const version = ++questionVersion.current;
    const report = (message: string) => reportIfCurrent(message, version);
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
  async function showSessions(
    next: Filter,
    opening = false,
    referToSelection = false,
    spoken = false,
  ) {
    setFilter(next);
    setShowMatches(true);
    const rows = sessionRows(data?.rows ?? [], next);
    spokenSessions.current = spoken ? rows.slice(0, 3) : [];
    if (opening) {
      let choice = rows.length === 1 ? rows[0] : null;
      if (
        referToSelection &&
        selected &&
        (!next.providers?.length || next.providers.includes(selected.source))
      ) {
        const stillVisible = rows.some(
          (r) =>
            r.id === selected.id &&
            (r.source === selected.source ||
              r.also_seen_in === selected.source),
        );
        if (stillVisible) choice = selected;
      }
      if (choice) {
        await reopen(choice);
        return;
      }
    }
    if (!rows.length) {
      setSelected(null);
      if (
        data &&
        next.providers?.length &&
        !next.providers.some((p) => data.enabled.includes(p))
      ) {
        const requested = next.providers.map((p) => names[p]).join(" or ");
        report(
          "Enable " +
            requested +
            " to see " +
            (next.providers.length === 1 ? "its" : "their") +
            " sessions.",
        );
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
    } else if (spoken) {
      setSelected(null);
      const choices = spokenSessions.current.map((row, index) => {
        const project = row.project.split(/[\\/]/).filter(Boolean).pop();
        return (
          index +
          1 +
          ". " +
          names[row.source] +
          ", " +
          row.title.slice(0, 65) +
          (project ? ", " + project : "") +
          ", " +
          labels[row.status] +
          "."
        );
      });
      const count = rows.length + " matching sessions.";
      const prompt = choices.length === 2
        ? "Say open the first or second one."
        : "Say open the first, second or third one.";
      report([count, ...choices, prompt].join(" "), questionVersion.current, [...choices, prompt]);
    } else
      report(
        opening
          ? "Which project? Choose a session below."
          : rows.length + " matching sessions.",
      );
  }
  useEffect(() => {
    if (!expanded) setShowMatches(false);
  }, [expanded]);
  const reportIfCurrent = report;
  // With LearnKit turned on, Pip reports which steps it took for a request so it can learn them.
  // Steps carry no message text, numbers or titles.
  const routine = useRef<{ task: string; steps: { tool: string; args: Record<string, unknown>; ok: boolean; result: string }[] } | null>(null);
  function step(tool: string, args: Record<string, unknown>, ok: boolean, result = "") {
    routine.current?.steps.push({ tool, args, ok, result: result.slice(0, 300) });
  }
  async function ask(input: string, spoken = false) {
    const current = { task: input.trim().slice(0, 300), steps: [] };
    routine.current = current;
    try {
      await askNow(input, spoken);
    } finally {
      if (routine.current === current) routine.current = null;
      if (current.steps.length)
        void invoke("learn_routine", { task: current.task, steps: current.steps.slice(0, 12), reply: "" }).catch(() => {});
    }
  }
  async function askNow(input: string, spoken = false) {
    const version = ++questionVersion.current;
    const report = (message: string) => reportIfCurrent(message, version);
    if (commandField.current) commandField.current.value = input;
    setHasCommand(Boolean(input.trim()));
    const translated = input
      .trim()
      .replace(/^(?:abre|abrir)\s+/i, "open ")
      .replace(/^(.+?)\s+खोलो[।.!]?$/u, "open $1")
      .replace(
        /^(?:busca|buscar) (?:fotos|imágenes) (?:de|con) (?:un |una )?/i,
        "find photos of ",
      )
      .replace(/^anota\s+/i, "save note ")
      .replace(/^नोट लिखो\s+/u, "save note ")
      .replace(/^preg[uú]ntale a (claude|codex)\s+/i, "ask $1 ");
    let words = translated
      .trim()
      .toLowerCase()
      .replace(/\bco[ -]pilot\b/g, "copilot")
      .replace(/^(?:hey )?pip[, ]+/, "")
      .replace(/^(?:(?:can|could|would) you )?(?:please )?/, "")
      .replace(/[?.!]+$/, "");
    if (!words) return;
    stopPlayback();
    setShowMatches(false);
    const literal = translated.trim().replace(/^(?:hey )?pip[, ]+/i, "");
    if (spoken && whatsapp.current) {
      const turn = nextWhatsAppTurn(whatsapp.current, input.trim(), contacts());
      whatsapp.current = null;
      if (turn) {
        try {
          if (turn.open) await invoke("open_whatsapp_chat", turn.open);
          if (version !== questionVersion.current || !live.current) return;
          whatsapp.current = turn.state;
          if (turn.remember)
            rememberContact(turn.remember.name, turn.remember.number);
          report(turn.reply);
        } catch (e) {
          report(errorMessage(e, "Could not open the WhatsApp chat."));
        }
        return;
      }
    }
    if (!spoken) whatsapp.current = null;
    const ordinal =
      spoken &&
      words.match(
        /^(?:open|resume) (?:the )?(first|second|third)(?: one| session)?$/,
      );
    if (ordinal) {
      const row =
        spokenSessions.current[
          ["first", "second", "third"].indexOf(ordinal[1])
        ];
      if (
        row &&
        data?.rows.some(
          (current) =>
            current.id === row.id &&
            (current.source === row.source ||
              current.also_seen_in === row.source),
        )
      )
        await reopen(row);
      else report("Ask me to list your sessions again.");
      return;
    }
    spokenSessions.current = [];
    if (
      /^(?:what did i (?:send|share with) (?:you|pip) yesterday|(?:give me |read |show )?(?:my |the )?(?:morning briefing|yesterday.s (?:saves|messages)))$/.test(
        words,
      )
    ) {
      report(await readBriefing(words.includes("briefing")));
      return;
    }
    const explicitCloud = literal.match(/^ask (?:pip )?cloud[,: ]+(.+)$/is);
    async function cloudAnswer(question: string) {
      try {
        await modelAnswer("answer_cloud_question", { question }, version);
      } catch (e) {
        report(errorMessage(e, "Could not get a cloud answer."));
      }
    }
    if (explicitCloud) {
      await cloudAnswer(explicitCloud[1]);
      return;
    }
    const handoff = draftRequest(literal);
    if (handoff) {
      setDraft(handoff);
      report("Review your draft.");
      return;
    }
    if (
      /^(?:show |open |what.s (?:on )?)?(?:my day|my tasks|my reminders|my habits|my notes|today.s tasks)$/.test(
        words,
      )
    ) {
      step("open_my_day", {}, true);
      openDay();
      return;
    }
    if (
      /^(?:start|open|show) (?:my |a )?focus(?: timer| session)?$/.test(words)
    ) {
      step("open_focus", {}, true);
      openFocus();
      return;
    }
    const reminder = reminderTime(literal);
    const entry = literal.match(
      /^(?:add(?: a)?|save(?: a)?|make(?: a)?|create(?: a)?|take(?: a)?) (task|habit|note)(?: to)?[,: ]+(.+)$/is,
    );
    if (reminder || entry) {
      const kind: Kind = reminder
        ? "reminder"
        : (entry![1].toLowerCase() as Kind);
      const title = reminder?.title ?? entry![2];
      if (reminder?.due === null) {
        openDay({ kind, title });
        return;
      }
      try {
        await saveDay(crypto.randomUUID(), kind, title, reminder?.due ?? null);
        step("add_to_my_day", { kind }, true);
        report(
          reminder
            ? "Reminder set for " +
                new Date(reminder.due! * 1000).toLocaleString() +
                "."
            : kind[0].toUpperCase() + kind.slice(1) + " saved.",
        );
      } catch (e) {
        step("add_to_my_day", { kind }, false);
        report(errorMessage(e, "Could not save this item."));
      }
      return;
    }
    const photo = literal.match(
      /^(?:look for|find|show(?: me)?|search(?: for)?) (?:my )?(?:photos?|pictures?|images?)(?:\s+(?:of|with|showing|containing)\s+(?:an? |the )?(.+))?$/i,
    );
    const files = literal.match(
      /^(?:find|search(?: for)?|look for|show me) (?:my |the |a )?(?:file(?:s)?(?: called| named)?\s+)?(.+)$/i,
    );
    if (photo) {
      step("find_files", { photos: true }, true);
      openFiles(photo[1] ?? "", true);
      return;
    }
    if (
      files &&
      !/\b(sessions?|chats?|assistants?|agents?|copilot|codex|claude|threads?)\b/i.test(
        literal,
      )
    ) {
      step("find_files", { photos: false }, true);
      openFiles(files[1], false);
      return;
    }
    const followSession = words.match(
      /^(?:open|resume) (?:the |that )?(?:(claude|codex|copilot) )?(?:one|that one)$/,
    );
    if (followSession) {
      await showSessions(
        {
          ...filter,
          providers: followSession[1]
            ? sessionProviders(words)
            : filter.providers,
        },
        true,
        true,
        spoken,
      );
      return;
    }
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
        step("open_project_folder", { source: row.source }, true);
      } catch (e) {
        step("open_project_folder", { source: row.source }, false);
        report(errorMessage(e, "Folder unavailable."));
      }
      return;
    }
    const providers = sessionProviders(words);
    const attention = asksForAttention(words);
    if (
      attention ||
      /\bsessions?\b|\b(done|finished|completed)\b/.test(words)
    ) {
      // "for me" and "for my approval" describe the question, not a project.
      const projectPattern = attention
        ? /\b(?:with|for) (?!me\b|(?:my )?(?:approval|input|decision|attention|permission)\b)(.+)$/
        : /\b(?:with|for) (.+)$/;
      const term =
        words.match(/\b(?:called|named) (.+)$/)?.[1] ??
        words.match(projectPattern)?.[1] ??
        (!attention
          ? words.match(/\bsession (?!done\b|finished\b|complete\b)(.+)$/)?.[1]
          : undefined);
      const next = {
        providers,
        term,
        attention,
      };
      step("show_sessions", { attention }, true);
      await showSessions(
        next,
        /^(open|resume)\b/.test(words) && !/sessions$/.test(words),
        /\bthat\b/.test(words),
        spoken,
      );
      return;
    }
    const app = words.match(/^(?:open|launch|start) (?:my |the )?(.+)$/);
    if (app) {
      const name = app[1].replace(/^whats\s*app$/i, "whatsapp");
      try {
        const result = await invoke<string>("launch_app", { name });
        step("launch_app", { name }, true, result);
        if (version !== questionVersion.current || !live.current) return;
        if (spoken && name === "whatsapp" && /^opening\b/i.test(result))
          whatsapp.current = { step: "recipient" };
        report(result);
      } catch (e) {
        step("launch_app", { name }, false);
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
          await showSessions(
            { attention: route === "attention", providers },
            false,
            false,
            spoken,
          );
          return;
        }
      } catch (e) {
        if (live.current && version === questionVersion.current)
          report(errorMessage(e, "Local model unavailable."));
        return;
      }
    }
    if (
      cloudDefault &&
      /^(?:what|who|where|when|why|how|can|could|does|do|is|are|explain|describe|summari[sz]e|tell me about)\b/.test(
        words,
      )
    ) {
      await cloudAnswer(input);
      return;
    }
    if (data?.local_chat) {
      try {
        const answer = await modelAnswer("answer_locally", {
          question: input,
          language,
          history: chatHistory.current,
        }, version);
        if (!live.current || version !== questionVersion.current) return;
        chatHistory.current = [
          ...chatHistory.current,
          [input, answer] as [string, string],
        ].slice(-3);
      } catch (e) {
        if (live.current && version === questionVersion.current)
          report(errorMessage(e, "Local model unavailable."));
      }
    } else report("Try “open VS Code” or “which sessions need me?”");
  }
  const rows =
    expanded && showMatches ? sessionRows(data?.rows ?? [], filter) : [];
  return (
    <section
      className={"commands-panel" + (expanded ? " expanded" : "")}
      aria-label="Pip assistant"
    >
      <div className="hero">
      {children}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(commandField.current?.value ?? "");
        }}
      >
        {expanded && <label htmlFor="pip-command">Ask Pip</label>}
        <div className="command-input">
          {expanded && (
            <>
              <input
                id="pip-command"
                ref={commandField}
                onChange={(e) => setHasCommand(Boolean(e.target.value.trim()))}
                placeholder="Open VS Code"
                maxLength={3000}
              />
              <button className="save-button" disabled={!hasCommand}>
                Ask
              </button>
            </>
          )}
          {(data?.available || data?.mac_voice) && (
            <CommandVoice
              whisper={language === "auto" && whisper && !data?.mac_voice}
              language={language}
              primary={!expanded}
              converse={speak && follow}
              stopReply={() => {
                questionVersion.current++;
                chatHistory.current = [];
                whatsapp.current = null;
                spokenSessions.current = [];
                stopPlayback();
              }}
              submit={async (words) => {
                await ask(words, true);
                await speech.current?.done;
              }}
              startConversation={() => {
                whatsapp.current = null;
                spokenSessions.current = [];
                window.speechSynthesis?.getVoices();
                playback.current ??= new AudioContext();
                void playback.current.resume();
                setSpeak(true);
                if (expanded) setFollow(true);
              }}
              message={report}
            />
          )}
          <button
            type="button"
            className="choose-button"
            aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}
          >
            Assistant options
          </button>
        </div>
        {expanded && (data?.available || data?.mac_voice) && (
          <label className="source-choice">
            <input
              type="checkbox"
              checked={speak}
              onChange={(e) => {
                const on = e.target.checked;
                setSpeak(on);
                stopPlayback();
                if (on) {
                  window.speechSynthesis?.getVoices();
                  playback.current ??= new AudioContext();
                  void playback.current.resume();
                }
              }}
            />
            Read replies aloud with a local voice
          </label>
        )}
      </form>
      </div>
      <AssistantSetup
        cloudDefault={cloudDefault}
        changeDefault={changeCloudDefault}
      />
      {draft && (
        <DraftReview
          key={JSON.stringify(draft)}
          draft={draft}
          close={() => setDraft(null)}
        />
      )}
      <p role="status" className="feedback">
        {reply}
      </p>
      {expanded && (
        <>
          <details
            onToggle={(e) => {
              if (e.currentTarget.open) {
                window.speechSynthesis?.getVoices();
                void invoke<string[]>("speech_languages")
                  .then((r) => setLanguages(Array.isArray(r) ? r : []))
                  .catch(() => {});
              }
            }}
          >
            <summary>Command preferences</summary>
            <label>
              Speech language
              <select
                value={language}
                onChange={(e) => {
                  setLanguage(e.target.value);
                  localStorage.setItem("pip-speech-language", e.target.value);
                }}
              >
                <option value="auto">Device default</option>
                {[
                  ...new Set([
                    ...languages,
                    ...(language === "auto" ? [] : [language]),
                  ]),
                ].map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={follow}
                onChange={(e) => {
                  setFollow(e.target.checked);
                  localStorage.setItem(
                    "pip-follow-up",
                    e.target.checked ? "on" : "off",
                  );
                }}
              />{" "}
              Listen for five seconds after a spoken reply
            </label>
            {!data?.mac_voice && (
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
                    {data?.whisper_available
                      ? "English Whisper"
                      : "Windows speech"}
                  </option>
                  <option value="system">Windows speech</option>
                  <option value="whisper" disabled={!data?.whisper_available}>
                    English Whisper pack
                  </option>
                </select>
              </label>
            )}
            {data?.available && !data.whisper_available && (
              <button
                className="choose-button"
                disabled={installing}
                onClick={async () => {
                  setInstalling(true);
                  setReply(
                    "Downloading and verifying the English speech pack…",
                  );
                  try {
                    await invoke("install_command_speech");
                    setData(await invoke<Snapshot>("session_state"));
                    setReply("English speech is ready on this PC.");
                  } catch (e) {
                    setReply(
                      errorMessage(
                        e,
                        "Couldn’t download the English speech pack.",
                      ),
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
            <p>
              Teach a shortcut by typing “when I say my editor, open VS Code”.
            </p>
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
              {data.enabled.includes("claude") && (
                <>
                  <label className="source-choice">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={data.approvals ?? false}
                      onChange={async (e) => {
                        const enabled = e.target.checked;
                        setBusy(true);
                        revision.current++;
                        try {
                          setData(
                            await invoke<Snapshot>("enable_phone_approvals", {
                              enabled,
                            }),
                          );
                        } catch (error) {
                          report(
                            errorMessage(
                              error,
                              "Couldn’t change phone approvals.",
                            ),
                          );
                        } finally {
                          setBusy(false);
                        }
                      }}
                    />
                    Answer permission prompts from my phone
                  </label>
                  <p>
                    While Pip is open on your phone, Claude Code asks your
                    paired phone first. With no answer within 90 seconds, it
                    asks in the terminal.
                  </p>
                </>
              )}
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
          {showMatches && (
            <div className="section-heading">
              <h2>Matching sessions</h2>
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
          )}
          {showMatches && currentLimits(data?.limits).length > 0 && (
            <section className="usage" aria-label="Codex usage">
              {currentLimits(data?.limits).map((limit) => (
                <p key={limit.label} className={limit.used_percent >= 80 ? "warning" : undefined}>
                  {describeLimit(limit)}
                </p>
              ))}
            </section>
          )}
          {showMatches && !rows.length && (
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
        </>
      )}
    </section>
  );
}
