import { useEffect, useRef, useState } from "react";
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
import { profile } from "./work";
import type { LegacyItem } from "./work";
import { errorMessage, library } from "./library";
import type { Screenshot, Selection } from "./library";
import sprout from "../../../website/dist/assets/sprout-wave.webp";
import sproutIcon from "../../../website/dist/assets/sprout-icon.png";

/** Opens the circle over the screen. Pip steps aside first, so the copy shows what's behind it. */
function CaptureActions() {
  const [shortcut, setShortcut] = useState<{ label: string; registered: boolean } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    void invoke<{ label: string; registered: boolean }>("circle_shortcut").then(setShortcut).catch(() => {});
    const failed = (event: Event) => setError(String((event as CustomEvent).detail || "Pip couldn’t copy the screen."));
    window.addEventListener("pip-circle-error", failed);
    return () => window.removeEventListener("pip-circle-error", failed);
  }, []);
  async function start(mode: "ask" | "save") {
    setError("");
    try {
      await invoke("start_circle", { mode });
    } catch (cause) {
      setError(errorMessage(cause, "Pip couldn’t copy the screen."));
    }
  }
  return (
    <section className="capture-actions" aria-label="Capture from your screen">
      <button type="button" className="capture-action" onClick={() => void start("ask")}>
        <span aria-hidden="true" className="capture-glyph">◌</span>
        <span><strong>Circle to ask</strong><small>Ask about anything on screen</small></span>
      </button>
      <button type="button" className="capture-action" onClick={() => void start("save")}>
        <span aria-hidden="true" className="capture-glyph">▣</span>
        <span><strong>Save a window</strong><small>Keep it, words and all</small></span>
      </button>
      {shortcut?.registered && <p className="shortcut-hint">Anywhere: <kbd>{shortcut.label}</kbd></p>}
      {error && <p className="feedback error" role="alert">{error}</p>}
    </section>
  );
}

function CaptureForm({ onSaved }: { onSaved: () => void }) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const [project, setProject] = useState("");
  const [reason, setReason] = useState("");
  const [operation, setOperation] = useState<"pick" | "save" | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const projectInput = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLButtonElement>(null);
  const saving = operation === "save";
  const busy = operation !== null;

  async function choose() {
    setOperation("pick");
    setNotice("");
    setError("");
    try {
      const picked = await library.pick();
      if (picked) {
        setSelection(picked);
        projectInput.current?.focus();
      }
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t choose a screenshot. Try opening the picker again."));
    } finally {
      setOperation(null);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (busy || !selection) return;
    setOperation("save");
    setError("");
    setNotice("");
    try {
      const item = await library.save(selection.token, project.trim(), reason.trim());
      setSelection(null);
      setReason("");
      setNotice(item.project ? `Saved ${item.filename} to ${item.project}.` : `Saved ${item.filename}.`);
      onSaved();
      requestAnimationFrame(() => picker.current?.focus());
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t save this screenshot. Your details are still here."));
    } finally {
      setOperation(null);
    }
  }

  return (
    <section className="capture-card" aria-labelledby="capture-heading">
      <div className="section-heading">
        <h2 id="capture-heading">Save a screenshot</h2>
      </div>
      <form onSubmit={save}>
        <div className="file-choice">
          <span aria-hidden="true" className="photo-symbol">▧</span>
          <div className="file-detail">
            <strong>{selection?.filename ?? "Screenshot file"}</strong>
            <span>{selection ? "Ready to save" : "PNG or JPEG"}</span>
          </div>
          <button type="button" className="choose-button" onClick={choose} ref={picker} disabled={busy}>
            {operation === "pick" ? "Choosing…" : selection ? "Change screenshot" : "Choose screenshot"}
          </button>
        </div>
        <label htmlFor="project">Project <span className="optional" aria-hidden="true">optional</span></label>
        <input id="project" ref={projectInput} value={project} readOnly={saving}
               placeholder="e.g. Desk lamp" onChange={e => setProject(e.target.value)} />
        <label htmlFor="reason">Why I saved this <span className="optional" aria-hidden="true">optional</span></label>
        <textarea id="reason" rows={3} value={reason} readOnly={saving}
                  placeholder="What will you want to remember?" onChange={e => setReason(e.target.value)} />
        <button type="submit" className="save-button" disabled={busy || !selection}>
          {saving ? "Saving…" : "Save screenshot"}
        </button>
        {error && <p className="feedback error" role="alert">{error}</p>}
        <p className="feedback" role="status">{notice}</p>
      </form>
    </section>
  );
}

type SearchState =
  | { kind: "loading" }
  | { kind: "ready"; items: (Screenshot | LegacyItem)[]; errors: string[] };

function savedTime(item: Screenshot | LegacyItem) {
  if ("captureId" in item) return item.createdAt * 1000;
  const time = Date.parse(item.added);
  return Number.isFinite(time) ? time : -Infinity;
}

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function Result({ item, query }: { item: Screenshot; query: string }) {
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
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

  return (
    <article className="result">
      <div className="result-top">
        {item.project && <span className="project-tag">{item.project}</span>}
        <time dateTime={savedAt.toISOString()}>{dateFormat.format(savedAt)}</time>
      </div>
      <h3>{item.reason || item.filename}</h3>
      <div className="provenance"><strong>{item.filename}</strong><span>{item.origin}</span></div>
      <div className="result-actions">
        {matched && matched.length > 0 && <span className="match">Matched {matched.join(" and ")}</span>}
        <button type="button" aria-label="Open original" disabled={opening} onClick={open}>
          {opening ? "Opening…" : "Open original"} <span aria-hidden="true">↗</span>
        </button>
      </div>
      {error && <p className="feedback error" role="alert">{error}</p>}
    </article>
  );
}

function SavedLibrary({ query, setQuery, revision }: {
  query: string; setQuery: (value: string) => void; revision: number;
}) {
  const [state, setState] = useState<SearchState>({ kind: "loading" });
  const [retry, setRetry] = useState(0);

  // A window saved from the circle overlay appears when the Desk comes back to the front.
  useEffect(() => {
    const again = () => setRetry(value => value + 1);
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, []);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(async () => {
      setState({ kind: "loading" });
      const term = query.trim();
      const [captures, imported] = await Promise.allSettled([library.search(term), profile.search(term)]);
      if (!active) return;
      const items: (Screenshot | LegacyItem)[] = [];
      const errors = [];
      if (captures.status === "fulfilled") items.push(...captures.value);
      else errors.push(errorMessage(captures.reason, "Couldn’t read your saved screenshots."));
      if (imported.status === "fulfilled") items.push(...imported.value);
      else errors.push(errorMessage(imported.reason, "Couldn’t read your imported saves."));
      items.sort((left, right) => savedTime(right) - savedTime(left));
      setState({ kind: "ready", items, errors: [...new Set(errors)] });
    }, query.trim() ? 140 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [query, revision, retry]);

  return (
    <section className="library" aria-labelledby="library-heading">
      <div className="section-heading">
        <h2 id="library-heading">Saved items</h2>
        {state.kind === "ready" && <span className="count" aria-label={`${state.items.length} results`}>{state.items.length}</span>}
      </div>
      <label className="search-field">
        <span aria-hidden="true" className="search-icon" />
        <span className="sr-only">Search saved screenshots</span>
        <input type="search" value={query} aria-describedby="library-contents" placeholder="Search by reason, project or filename"
               onChange={event => setQuery(event.target.value)} />
      </label>
      <span className="sr-only" id="library-contents">Includes screenshots, imported notes, links and media.</span>
      {state.kind === "loading" && <p className="working" role="status">Looking for saved items…</p>}
      {state.kind === "ready" && state.errors.length > 0 && <div className="search-error">
        {state.errors.map(message => <p key={message} role="alert">{message}</p>)}
        <button type="button" className="choose-button" onClick={() => setRetry(retry + 1)}>Try again</button>
      </div>}
      {state.kind === "ready" && (
        state.items.length > 0
          ? <div className="results">{state.items.map(item => "captureId" in item
              ? <Result key={"capture:" + item.captureId} item={item} query={query} />
              : <ImportedSave key={item.importId + ":" + item.id} item={item} query={query} />)}</div>
          : state.errors.length === 0 && <div className="empty-state" role="status">
              <span aria-hidden="true" className="empty-picture"><span /></span>
              <h3>{query.trim() ? "No matching screenshots" : "No screenshots saved yet"}</h3>
              <p>{query.trim() ? "Try another word from a saved item’s reason, project or source." : "Choose a screenshot or bring in earlier saves with Profile import."}</p>
            </div>
      )}
    </section>
  );
}

const views = {
  Screenshots: ["My Pip", "Speak to your companion, or find something you saved."],
  "My day": ["My day", "Tasks, reminders, notes and daily habits."],
  Files: ["Find files", "Search the folders you choose."],
  "Phone inbox": ["Phone inbox", "Find what you sent to Pip from your phone."],
  "Project work": ["Project work", "Leave a next step and pick up where you stopped."],
  "Profile import": ["Profile import", "Bring saved work from an earlier version of Pip."],
} as const;
type View = keyof typeof views;

export function Desk() {
  const [view, setView] = useState<View>("Screenshots");
  const [assistantOptions, setAssistantOptions] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  function navigate(next: View) {
    setAssistantOptions(false);
    setView(next);
    requestAnimationFrame(() => heading.current?.focus());
  }
  const [query, setQuery] = useState("");
  const [revision, setRevision] = useState(0);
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
          <div className="brand"><img src={sproutIcon} alt="" />Pip</div>
          <span className="local-status"><span aria-hidden="true" />Memories on this device</span>
        </div>
      </header>
      <div className="app-frame">
      <main className="desk-main">
        {due.length>0&&<section className="confirmation" aria-label="Due reminders"><strong role="alert">Reminder · {due[0].title}</strong> <button onClick={()=>{setDayDraft(undefined);navigate("My day");}}>View {due.length===1?"reminder":due.length+" reminders"}</button></section>}
        <Commands expanded={assistantOptions} setExpanded={setAssistantOptions} openDay={draft=>{setDayDraft(draft);navigate("My day");}}
          openFiles={(q,photos)=>{setFileQuery({query:q,photos});navigate("Files");}} openFocus={()=>navigate("Project work")}>
          <div className="hero-copy">
            <h1 ref={heading} tabIndex={-1}>{views[view][0]}</h1>
            <p>{views[view][1]}</p>
          </div>
          <div className="sprout" aria-hidden="true"><img src={sprout} alt="" width="350" height="350" /></div>
        </Commands>
        <div className="workspace" hidden={view !== "Screenshots"}>
          <CaptureActions />
          <CaptureForm onSaved={() => { setQuery(""); setRevision(value => value + 1); }} />
          {view === "Screenshots" && <SavedLibrary query={query} setQuery={setQuery} revision={revision} />}
        </div>
        {view === "Project work" && <ProjectWork />}
        {view === "Phone inbox" && <><PhoneLink /><ImportedLibrary revision={0} fromPhone /></>}
        {view === "Profile import" && <ProfileImport />}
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
