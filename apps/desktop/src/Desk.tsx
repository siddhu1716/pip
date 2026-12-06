import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import type { FormEvent } from "react";
import { ProjectWork } from "./ProjectWork";
import { Commands } from "./Commands";
import { DeskIcon } from "./DeskIcon";
import { Day, useDay } from "./Day";
import type {Kind} from "./Day";
import { Files } from "./Files";
import { ImportedLibrary, ImportedSave, ProfileImport } from "./ProfileImport";
import { PhoneLink } from "./PhoneLink";
import { MemorySettings } from "./Memory";
import { phoneInbox, profile } from "./work";
import type { LegacyItem } from "./work";
import { errorMessage, library } from "./library";
import type { Screenshot } from "./library";
import { Avatar, LookChoice, useLook } from "./Look";
import type { Look } from "./Look";

type Shortcut = { label: string; registered: boolean };

function useShortcut() {
  const [shortcut, setShortcut] = useState<Shortcut | null>(null);
  useEffect(() => { void invoke<Shortcut>("circle_shortcut").then(setShortcut).catch(() => {}); }, []);
  return shortcut;
}

const picture = (files?: FileList | null) => [...(files ?? [])].find(file => /^image\/(png|jpeg)$/.test(file.type));

const glyphs = {
  circle: "M12 4.5c4.4 0 8 2.6 8 6.2s-3.6 6.3-8 6.3c-1.2 0-2.4-.2-3.4-.6L5 19l1.1-3.5C4.8 14.3 4 12.6 4 10.7 4 7.1 7.6 4.5 12 4.5z",
  window: "M3.5 5h17v14h-17z M3.5 9h17 M6.5 7h.01 M9 7h.01",
  add: "M12 5v14 M5 12h14",
} as const;

function Glyph({ name }: { name: keyof typeof glyphs }) {
  return <span aria-hidden="true" className="capture-glyph">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round"
         strokeLinejoin="round" strokeDasharray={name === "circle" ? "2.6 2.6" : undefined} focusable="false"><path d={glyphs[name]} /></svg>
  </span>;
}

/**
 * Every way to keep something, with nothing to fill in first: circle to ask, save a window,
 * add a screenshot, or paste or drop one anywhere on Home. A note can follow on the saved item.
 */
function CaptureActions({ onSaved }: { onSaved: () => void }) {
  const shortcut = useShortcut();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [adding, setAdding] = useState(false);
  const [dropping, setDropping] = useState(false);
  const addButton = useRef<HTMLButtonElement>(null);

  const saved = useCallback((item: Screenshot) => {
    setNotice(`Saved ${item.filename}.`);
    onSaved();
  }, [onSaved]);

  useEffect(() => {
    const failed = (event: Event) => setError(String((event as CustomEvent).detail || "Pip couldn’t copy the screen."));
    async function keep(file: File, origin: "paste" | "drop") {
      setError(""); setNotice(""); setAdding(true);
      try {
        saved(await library.add(file, origin));
      } catch (cause) {
        setError(errorMessage(cause, "Couldn’t save that picture. Try a PNG or JPEG."));
      } finally {
        setAdding(false);
      }
    }
    const paste = (event: ClipboardEvent) => {
      // Pasting into a text field stays ordinary pasting.
      if ((event.target as Element | null)?.closest?.("input, textarea, [contenteditable='true']")) return;
      const file = picture(event.clipboardData?.files);
      if (!file) return;
      event.preventDefault();
      void keep(file, "paste");
    };
    const over = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      setDropping(true);
    };
    const leave = (event: DragEvent) => { if (!event.relatedTarget) setDropping(false); };
    const drop = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      setDropping(false);
      const file = picture(event.dataTransfer.files);
      if (file) void keep(file, "drop");
      else setError("Drop a PNG or JPEG picture.");
    };
    window.addEventListener("pip-circle-error", failed);
    document.addEventListener("paste", paste);
    document.addEventListener("dragover", over);
    document.addEventListener("dragleave", leave);
    document.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("pip-circle-error", failed);
      document.removeEventListener("paste", paste);
      document.removeEventListener("dragover", over);
      document.removeEventListener("dragleave", leave);
      document.removeEventListener("drop", drop);
    };
  }, [saved]);

  async function start(mode: "ask" | "save") {
    setError(""); setNotice("");
    try {
      await invoke("start_circle", { mode });
    } catch (cause) {
      setError(errorMessage(cause, "Pip couldn’t copy the screen."));
    }
  }

  async function add() {
    if (adding) return;
    setAdding(true); setError(""); setNotice("");
    try {
      const picked = await library.pick();
      if (picked) saved(await library.save(picked.token, "", ""));
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t save this screenshot. Try again."));
    } finally {
      setAdding(false);
      // The file dialog can leave nothing focused. Return to the button then, but never take focus
      // from wherever the keyboard has moved since.
      requestAnimationFrame(() => {
        if (!document.activeElement || document.activeElement === document.body) addButton.current?.focus();
      });
    }
  }

  return (
    <section className="capture-actions" aria-label="Save or ask">
      <button type="button" className="capture-action" aria-label="Circle to ask" aria-describedby="circle-hint" onClick={() => void start("ask")}>
        <Glyph name="circle" />
        <span><strong>Circle to ask</strong><small id="circle-hint">Ask about anything on screen</small></span>
      </button>
      <button type="button" className="capture-action" aria-label="Save a window" aria-describedby="window-hint" onClick={() => void start("save")}>
        <Glyph name="window" />
        <span><strong>Save a window</strong><small id="window-hint">Keep it, words and all</small></span>
      </button>
      <button type="button" className="capture-action" aria-label={adding ? "Saving…" : "Add a screenshot"} aria-describedby="add-hint"
              ref={addButton} onClick={() => void add()} disabled={adding}>
        <Glyph name="add" />
        <span><strong>{adding ? "Saving…" : "Add a screenshot"}</strong><small id="add-hint">Or paste or drop one here</small></span>
      </button>
      {shortcut?.registered && <p className="shortcut-hint">Circle from anywhere <kbd>{shortcut.label}</kbd></p>}
      <p className="feedback" role="status">{notice}</p>
      {error && <p className="feedback error" role="alert">{error}</p>}
      {dropping && <div className="drop-veil" aria-hidden="true">Drop to save to Pip</div>}
    </section>
  );
}

type Found =
  | { kind: "screenshot"; item: Screenshot }
  | { kind: "imported" | "phone"; item: LegacyItem };

type SearchState =
  | { kind: "loading" }
  | { kind: "ready"; items: Found[]; errors: string[] };

function savedTime(found: Found) {
  if (found.kind === "screenshot") return found.item.createdAt * 1000;
  const time = Date.parse(found.item.added);
  return Number.isFinite(time) ? time : -Infinity;
}

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function Result({ item, query, onChanged }: { item: Screenshot; query: string; onChanged: () => void }) {
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [project, setProject] = useState(item.project);
  const [reason, setReason] = useState(item.reason);
  const [noting, setNoting] = useState(false);
  const savedAt = new Date(item.createdAt * 1000);
  const needle = query.trim().toLocaleLowerCase();
  const matched = needle && [
    ["reason", item.reason], ["project", item.project], ["filename", item.filename],
  ].filter(([, value]) => value.toLocaleLowerCase().includes(needle)).map(([field]) => field);

  async function open() {
    setOpening(true);
    setError("");
    try {
      await library.open(item.id);
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t open the saved original. Try opening it again."));
    } finally {
      setOpening(false);
    }
  }

  async function note(event: FormEvent) {
    event.preventDefault();
    if (noting) return;
    setNoting(true);
    setError("");
    try {
      await library.annotate(item.captureId, project.trim(), reason.trim());
      setEditing(false);
      onChanged();
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t save the note. It’s still here."));
    } finally {
      setNoting(false);
    }
  }

  function edit() {
    setProject(item.project);
    setReason(item.reason);
    setEditing(true);
  }

  return (
    <article className="result">
      <div className="result-top">
        {item.project && <span className="project-tag">{item.project}</span>}
        <time dateTime={savedAt.toISOString()}>{dateFormat.format(savedAt)}</time>
      </div>
      <h3>{item.reason || item.filename}</h3>
      <div className="provenance"><strong>{item.filename}</strong><span>{item.origin}</span></div>
      {editing ? (
        <form className="note-form" onSubmit={note} aria-label={`Note for ${item.filename}`}>
          {/* Focus moves in as the form opens, so it can't follow a click into Project a frame later. */}
          <label>Why I saved this
            <textarea autoFocus rows={2} value={reason} maxLength={2000} readOnly={noting} placeholder="What will you want to remember?"
                      onChange={event => setReason(event.target.value)} />
          </label>
          <label>Project <span className="optional" aria-hidden="true">optional</span>
            <input value={project} maxLength={200} readOnly={noting} placeholder="e.g. Desk lamp" onChange={event => setProject(event.target.value)} />
          </label>
          <div className="note-actions">
            <button type="submit" className="save-button" disabled={noting}>{noting ? "Saving…" : "Save note"}</button>
            <button type="button" className="choose-button" disabled={noting} onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="result-actions">
          {matched && matched.length > 0 && <span className="match">Matched {matched.join(" and ")}</span>}
          <button type="button" onClick={edit}>{item.project || item.reason ? "Edit note" : "Add a note"}</button>
          <button type="button" aria-label="Open original" disabled={opening} onClick={open}>
            {opening ? "Opening…" : "Open original"} <span aria-hidden="true">↗</span>
          </button>
        </div>
      )}
      {error && <p className="feedback error" role="alert">{error}</p>}
    </article>
  );
}

/** Everything saved on this computer in one list: screenshots, windows, phone shares and imports. */
function SavedLibrary({ query, setQuery, revision, onChanged }: {
  query: string; setQuery: (value: string) => void; revision: number; onChanged: () => void;
}) {
  const [state, setState] = useState<SearchState>({ kind: "loading" });
  const [retry, setRetry] = useState(0);
  const [returned, setReturned] = useState(0);
  const shown = useRef({ query, retry });

  // A window saved from the circle overlay appears when the Desk comes back to the front.
  useEffect(() => {
    const again = () => setReturned(value => value + 1);
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, []);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(async () => {
      // A new search or Try again shows that Pip is looking. Any other refresh keeps the list in
      // place, so a note being written keeps what's typed.
      if (shown.current.query !== query || shown.current.retry !== retry) setState({ kind: "loading" });
      shown.current = { query, retry };
      const term = query.trim();
      const [captures, imported, phone] = await Promise.allSettled([library.search(term), profile.search(term), phoneInbox.search(term)]);
      if (!active) return;
      const items: Found[] = [];
      const errors = [];
      if (captures.status === "fulfilled") items.push(...captures.value.map(item => ({ kind: "screenshot" as const, item })));
      else errors.push(errorMessage(captures.reason, "Couldn’t read your saved screenshots."));
      if (imported.status === "fulfilled") items.push(...imported.value.map(item => ({ kind: "imported" as const, item })));
      else errors.push(errorMessage(imported.reason, "Couldn’t read your imported saves."));
      if (phone.status === "fulfilled") items.push(...phone.value.map(item => ({ kind: "phone" as const, item })));
      else errors.push(errorMessage(phone.reason, "Couldn’t read what your phone sent."));
      items.sort((left, right) => savedTime(right) - savedTime(left));
      setState({ kind: "ready", items, errors: [...new Set(errors)] });
    }, query.trim() ? 140 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [query, revision, retry, returned]);

  return (
    <section className="library" aria-labelledby="library-heading">
      <div className="section-heading">
        <h2 id="library-heading">Saved items</h2>
        {state.kind === "ready" && <span className="count" aria-label={`${state.items.length} results`}>{state.items.length}</span>}
      </div>
      <label className="search-field">
        <span aria-hidden="true" className="search-icon" />
        <span className="sr-only">Search saved screenshots</span>
        <input type="search" value={query} aria-describedby="library-contents" placeholder="Search words, notes, projects or file names"
               onChange={event => setQuery(event.target.value)} />
      </label>
      <span className="sr-only" id="library-contents">Includes screenshots, saved windows, phone shares, imported notes, links and media.</span>
      {state.kind === "loading" && <p className="working" role="status">Looking for saved items…</p>}
      {state.kind === "ready" && state.errors.length > 0 && <div className="search-error">
        {state.errors.map(message => <p key={message} role="alert">{message}</p>)}
        <button type="button" className="choose-button" onClick={() => setRetry(retry + 1)}>Try again</button>
      </div>}
      {state.kind === "ready" && (
        state.items.length > 0
          ? <div className="results">{state.items.map(found => found.kind === "screenshot"
              ? <Result key={"capture:" + found.item.captureId} item={found.item} query={query} onChanged={onChanged} />
              : <ImportedSave key={found.kind + ":" + found.item.importId + ":" + found.item.id} item={found.item} query={query} fromPhone={found.kind === "phone"} />)}</div>
          : state.errors.length === 0 && <div className="empty-state" role="status">
              <span aria-hidden="true" className="empty-picture"><span /></span>
              <h3>{query.trim() ? "No matching screenshots" : "No screenshots saved yet"}</h3>
              <p>{query.trim() ? "Try another word from a saved item’s note, project, text or source." : "Circle something, save a window, or paste a screenshot. Things you send from your phone appear here too."}</p>
            </div>
      )}
    </section>
  );
}

function Settings({ look, setLook }: { look: Look; setLook: (look: Look) => void }) {
  const shortcut = useShortcut();
  return (
    <>
      <LookChoice look={look} choose={setLook} />
      <section className="settings-card" aria-labelledby="shortcut-heading">
        <h2 id="shortcut-heading">Circle to ask</h2>
        {shortcut === null ? <p>Checking the shortcut…</p>
          : shortcut.registered ? <p>Press <kbd>{shortcut.label}</kbd> anywhere to circle something and ask Pip about it, or click a window to save it.</p>
          : <p role="status">Another app is using <kbd>{shortcut.label}</kbd>. Use Circle to ask on Home instead.</p>}
        <p className="settings-note">Pip copies the screen only when you ask. The circled part is never saved.</p>
      </section>
      <MemorySettings />
      <ProfileImport />
    </>
  );
}

const views = {
  Home: ["My Pip", "Ask, circle or save anything. It stays on this computer."],
  "My day": ["My day", "Tasks, reminders, notes and daily habits."],
  Files: ["Find files", "Search the folders you choose."],
  Phone: ["Phone", "Pair your phone and find what you sent to Pip."],
  Focus: ["Focus", "Leave a next step and pick up where you stopped."],
  Settings: ["Settings", "Your Pip’s look, shortcuts, memory and bringing in an earlier Pip."],
} as const;
type View = keyof typeof views;

export function Desk() {
  const [view, setView] = useState<View>("Home");
  const [assistantOptions, setAssistantOptions] = useState(false);
  const [look, setLook] = useLook();
  const heading = useRef<HTMLHeadingElement>(null);
  function navigate(next: View) {
    setAssistantOptions(false);
    setView(next);
    // The new view's heading takes focus on the next frame, unless focus has already moved on.
    const from = document.activeElement;
    requestAnimationFrame(() => {
      const now = document.activeElement;
      if (!now || now === document.body || now === from) heading.current?.focus();
    });
  }
  const [query, setQuery] = useState("");
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(value => value + 1), []);
  const day=useDay();
  const [dayDraft,setDayDraft]=useState<{kind:Kind;title:string}>();
  const [fileQuery,setFileQuery]=useState({query:"",photos:false});
  const [now,setNow]=useState(()=>Date.now());
  useEffect(()=>{
    const current=Date.now();
    if(day.rows.some(r=>!r.done && r.due!==null && r.due*1000>now && r.due*1000<=current)){
      setNow(current);return;
    }
    const next=day.rows.reduce((soonest,r)=>!r.done && r.due!==null && r.due*1000>current ? Math.min(soonest,r.due*1000) : soonest,Infinity);
    if(!Number.isFinite(next))return;
    const timer=setTimeout(()=>setNow(Date.now()),Math.min(2147483647,Math.max(1,next-current+30)));
    return ()=>clearTimeout(timer);
  },[day.rows,now]);
  const due=day.rows.filter(r=>r.due!==null&&!r.done&&r.due*1000<=now);
  const lastReminder=useRef("");
  const dueKey=due.map(r=>r.id).sort().join("|");
  useEffect(()=>{
    if(dueKey && lastReminder.current!==dueKey) void invoke("reminder_attention").catch(()=>{});
    lastReminder.current=dueKey;
  },[dueKey]);
  return (
    <>
      <header className="topbar">
        <div className="shell flex items-center justify-between gap-4">
          <div className="brand"><Avatar look={look} size={33} />Pip</div>
          <span className="local-status"><span aria-hidden="true" />Memories on this device</span>
        </div>
      </header>
      <div className="app-frame">
      <main className="desk-main">
        {due.length>0&&<section className="confirmation" aria-label="Due reminders"><strong role="alert">Reminder · {due[0].title}</strong> <button onClick={()=>{setDayDraft(undefined);navigate("My day");}}>View {due.length===1?"reminder":due.length+" reminders"}</button></section>}
        <Commands expanded={assistantOptions} setExpanded={setAssistantOptions} openDay={draft=>{setDayDraft(draft);navigate("My day");}}
          openFiles={(q,photos)=>{setFileQuery({query:q,photos});navigate("Files");}} openFocus={()=>navigate("Focus")}>
          <div className="hero-copy">
            <h1 ref={heading} tabIndex={-1}>{views[view][0]}</h1>
            <p>{views[view][1]}</p>
          </div>
          <div className="hero-avatar" aria-hidden="true"><Avatar look={look} hero /></div>
        </Commands>
        {view === "Home" && <div className="workspace">
          <CaptureActions onSaved={() => { setQuery(""); refresh(); }} />
          <SavedLibrary query={query} setQuery={setQuery} revision={revision} onChanged={refresh} />
        </div>}
        {view === "Focus" && <ProjectWork />}
        {view === "Phone" && <><PhoneLink /><ImportedLibrary revision={0} fromPhone /></>}
        {view === "Settings" && <Settings look={look} setLook={setLook} />}
        {view === "My day" && <Day {...day} initial={dayDraft}/>}
        {view === "Files" && <Files initial={fileQuery.query} onlyPhotos={fileQuery.photos}/>}
      </main>
      <nav className="desk-nav" aria-label="Desk views">
        {(Object.keys(views) as View[]).map(name => <button key={name} type="button" aria-pressed={view === name} onClick={() => {setDayDraft(undefined);setFileQuery({query:"",photos:false});navigate(name);}}><DeskIcon name={name} /><span>{name}</span></button>)}
      </nav>
      </div>
    </>
  );
}
