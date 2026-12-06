import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { errorMessage } from "./library";
import { work } from "./work";
import type { Checkpoint, Focus, WorkState } from "./work";

function useRequestId() {
  const request = useRef<{ key: string; id: string } | null>(null);
  return {
    forValues(...values: (number | string)[]) {
      const key = JSON.stringify(values);
      if (request.current?.key !== key) request.current = { key, id: crypto.randomUUID() };
      return request.current.id;
    },
    clear() { request.current = null; },
  };
}

function CheckpointDetails({ checkpoint }: { checkpoint: Checkpoint }) {
  const fields = [["Goal", checkpoint.goal], ["Progress", checkpoint.state], ["Blocker", checkpoint.blocker], ["Resources", checkpoint.resources]];
  return <article className="result checkpoint-detail">
    <div className="result-top">
      <span className="project-tag">{checkpoint.project}</span>
      {checkpoint.createdAt != null && <time dateTime={new Date(checkpoint.createdAt * 1000).toISOString()}>
        {new Date(checkpoint.createdAt * 1000).toLocaleString()}
      </time>}
    </div>
    <h3>{checkpoint.nextStep}</h3>
    {fields.some(([, value]) => value) && <dl>{fields.filter(([, value]) => value).map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
  </article>;
}

function FocusStatus({ focus, expired }: { focus: Focus; expired: () => void }) {
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    if (focus.endedAt !== null) return;
    let requested = false;
    function tick() {
      const current = Math.floor(Date.now() / 1000);
      setNow(current);
      if (!requested && current >= focus.deadline) { requested = true; expired(); }
    }
    tick();
    const timer = window.setInterval(tick, 1000);
    document.addEventListener("visibilitychange", tick);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [focus.id, focus.deadline, focus.endedAt, expired]);
  const remaining = Math.max(0, focus.deadline - now);
  const running = focus.endedAt === null;
  const title = running ? "Focus active" : focus.endedAt === focus.deadline ? "Focus completed" : "Focus finished early";
  return <section className="focus-status" aria-label="Focus session">
    <div className="result-top"><h3 role="status">{title}</h3>
      {running && <span className="clock" role="timer" aria-label="Time remaining">{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}</span>}
    </div>
    <strong>{focus.checkpoint.project}</strong>
    <p>{focus.checkpoint.nextStep}</p>
    <small>{running ? "Ends" : "Ended"} {new Date((focus.endedAt ?? focus.deadline) * 1000).toLocaleString()}</small>
  </section>;
}

export function ProjectWork() {
  const [state, setState] = useState<WorkState | null>(null);
  const [project, setProject] = useState("");
  const [step, setStep] = useState("");
  const [chosen, setChosen] = useState("");
  const [duration, setDuration] = useState("25");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  const saving = useRequestId();
  const starting = useRequestId();

  const refresh = useCallback(async () => {
    const version = ++sequence.current;
    try {
      const current = await work.read();
      if (version === sequence.current) { setState(current); setError(""); }
    } catch (cause) {
      if (version === sequence.current) setError(errorMessage(cause, "Couldn’t read your project work."));
    }
  }, []);
  useEffect(() => { void refresh(); return () => { sequence.current++; }; }, [refresh]);

  async function change(action: () => Promise<WorkState>, onSuccess?: () => void) {
    ++sequence.current;
    setBusy(true); setError(""); setMessage("");
    try {
      const current = await action();
      ++sequence.current;
      setState(current);
      onSuccess?.();
    } catch (cause) {
      setError(errorMessage(cause, "Couldn’t update your project work. Try again."));
    } finally { setBusy(false); }
  }
  function save(event: FormEvent) {
    event.preventDefault();
    const name = project.trim(), next = step.trim();
    if (!name || !next || busy) return;
    void change(() => work.save(saving.forValues(name, next), name, next), () => {
      saving.clear(); setStep(""); setChosen(""); setMessage("Checkpoint saved.");
    });
  }
  const resumed = state?.resumed;
  const selectedId = state?.checkpoints.find(c => c.id === chosen)?.id ??
    state?.checkpoints.find(c => c.project === resumed?.project)?.id ?? state?.checkpoints[0]?.id ?? "";
  const minutes = Number(duration);
  const active = state?.focus?.endedAt === null;
  function start(event: FormEvent) {
    event.preventDefault();
    if (!resumed || active || busy) return;
    void change(() => work.start(starting.forValues(resumed.id, minutes), resumed.id, minutes), starting.clear);
  }

  return <div className="workspace project-work">
    <div className="work-column">
      <section className="capture-card" aria-labelledby="save-checkpoint-title">
        <div className="section-heading"><h2 id="save-checkpoint-title">Leave a checkpoint</h2></div>
        <form onSubmit={save}>
          <label htmlFor="checkpoint-project">Checkpoint project</label>
          <input id="checkpoint-project" value={project} placeholder="Project name" required onChange={e => setProject(e.target.value)} />
          <label htmlFor="checkpoint-next">Next step</label>
          <textarea id="checkpoint-next" value={step} placeholder="What will you do when you come back?" required onChange={e => setStep(e.target.value)} />
          <button className="save-button" disabled={!state || busy || !project.trim() || !step.trim()}>Save checkpoint</button>
        </form>
      </section>
      <section className="capture-card" aria-labelledby="resume-title">
        <div className="section-heading"><h2 id="resume-title">Pick up a project</h2></div>
        <label htmlFor="resume-project">Saved project</label>
        <select id="resume-project" value={selectedId} onChange={e => setChosen(e.target.value)} disabled={!state?.checkpoints.length || busy}>
          {!state?.checkpoints.length && <option value="">No saved projects</option>}
          {state?.checkpoints.map(checkpoint => <option key={checkpoint.id} value={checkpoint.id}>{checkpoint.project}</option>)}
        </select>
        <button type="button" className="save-button" disabled={busy || !selectedId} onClick={() =>
          void change(() => work.resume(selectedId), () => setMessage("Checkpoint resumed."))}>Resume checkpoint</button>
      </section>
    </div>
    <div className="work-column">
      {error && <div className="search-error"><p role="alert">{error}</p><button type="button" className="choose-button" onClick={refresh} disabled={busy}>Reload project work</button></div>}
      {message && <p className="feedback" role="status">{message}</p>}
      {!state && !error && <p role="status">Loading project work…</p>}
      <section aria-labelledby="resumed-title">
        <div className="section-heading"><h2 id="resumed-title">Resumed checkpoint</h2></div>
        {resumed ? <CheckpointDetails checkpoint={resumed} /> : <p className="quiet">Save or resume a checkpoint to see your next step here.</p>}
      </section>
      <section className="capture-card" aria-labelledby="focus-title">
        <div className="section-heading"><h2 id="focus-title">Focus timer</h2></div>
        {state?.focus && <FocusStatus focus={state.focus} expired={refresh} />}
        {active && state?.focus ? <button type="button" className="save-button" disabled={busy} onClick={() =>
          void change(() => work.finish(state.focus!.id))}>Finish focus</button>
          : <form onSubmit={start}>
            <label htmlFor="focus-minutes">Focus duration in minutes</label>
            <input type="number" id="focus-minutes" min="1" max="180" step="1" required value={duration} onChange={e => setDuration(e.target.value)} />
            <button className="save-button" disabled={busy || !resumed || !Number.isInteger(minutes) || minutes < 1 || minutes > 180}>Start focus</button>
          </form>}
      </section>
    </div>
  </div>;
}
