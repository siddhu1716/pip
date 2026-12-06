import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, PointerEvent as ReactPointerEvent } from "react";
import { Channel, invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";
import sproutIcon from "../../../website/dist/assets/sprout-icon.png";
import "./circle.css";

type Shown = { title: string; x: number; y: number; width: number; height: number };
type Overlay = { image: string; width: number; height: number; mode: "ask" | "save"; shortcut: string; windows: Shown[] };
type Point = { x: number; y: number };
type Part = { x: number; y: number; width: number; height: number };

const prompts = [
  ["Explain", "Explain this briefly."],
  ["Summarize", "Summarize this in three short points."],
  ["Translate", "Translate any text here into English."],
] as const;

function windowAt(windows: Shown[], x: number, y: number) {
  const index = windows.findIndex(w => x >= w.x && x <= w.x + w.width && y >= w.y && y <= w.y + w.height);
  return index < 0 ? undefined : index;
}

/** The overlay over a still copy of the display. The circled part is never saved. */
export function CircleOverlay() {
  const [frame, setFrame] = useState<Overlay | null>(null);
  const [path, setPath] = useState<Point[]>([]);
  const [part, setPart] = useState<Part | null>(null);
  const [hover, setHover] = useState<number>();
  const [seen, setSeen] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const drawing = useRef(false);
  const dismissing = useRef(false);
  const asked = useRef(0);
  const input = useRef<HTMLInputElement>(null);

  const reset = useCallback(() => {
    asked.current++;
    setPath([]); setPart(null); setSeen(null); setAnswer(""); setQuestion(""); setError(""); setNotice("");
    setAsking(false); setSaving(false); setHover(undefined);
  }, []);

  const load = useCallback(async () => {
    reset();
    try {
      setFrame(await invoke<Overlay>("circle_frame"));
    } catch (cause) {
      setFrame(null);
      setError(errorMessage(cause, "Pip couldn’t copy the screen."));
      void invoke("reveal_circle");
    }
  }, [reset]);

  const close = useCallback(() => {
    reset();
    setFrame(null);
    void invoke("close_circle");
  }, [reset]);

  useEffect(() => {
    void load();
    const again = () => void load();
    window.addEventListener("pip-circle", again);
    return () => window.removeEventListener("pip-circle", again);
  }, [load]);

  useEffect(() => {
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);

  const fraction = (event: ReactPointerEvent) => ({ x: event.clientX / window.innerWidth, y: event.clientY / window.innerHeight });

  async function save(index: number | undefined) {
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      const saved = await invoke<{ filename: string }>("save_circle_window", { window: index ?? null });
      setNotice(`Saved ${saved.filename} to Pip ✓`);
      window.setTimeout(close, 900);
    } catch (cause) {
      setSaving(false);
      setError(errorMessage(cause, "Pip couldn’t save that window."));
    }
  }

  function down(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || (event.target as HTMLElement).closest(".circle-card, .circle-bar")) return;
    // A click beside an open card only puts it away.
    dismissing.current = part !== null;
    reset();
    drawing.current = true;
    event.currentTarget.setPointerCapture(event.pointerId);
    setPath([{ x: event.clientX, y: event.clientY }]);
  }

  function move(event: ReactPointerEvent<HTMLDivElement>) {
    if (!frame) return;
    if (!drawing.current) {
      if (!part) { const at = fraction(event); setHover(windowAt(frame.windows, at.x, at.y)); }
      return;
    }
    setPath(points => {
      const last = points[points.length - 1];
      return last && Math.hypot(last.x - event.clientX, last.y - event.clientY) < 3 ? points : [...points, { x: event.clientX, y: event.clientY }];
    });
  }

  async function up(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawing.current || !frame) return;
    drawing.current = false;
    const points = [...path, { x: event.clientX, y: event.clientY }];
    const xs = points.map(p => p.x), ys = points.map(p => p.y);
    const left = Math.min(...xs), top = Math.min(...ys), right = Math.max(...xs), bottom = Math.max(...ys);
    if (right - left < 12 && bottom - top < 12) {
      setPath([]);
      if (dismissing.current) return;
      const at = fraction(event);
      const index = windowAt(frame.windows, at.x, at.y);
      if (index !== undefined) await save(index);
      return;
    }
    const chosen = { x: left / window.innerWidth, y: top / window.innerHeight,
      width: (right - left) / window.innerWidth, height: (bottom - top) / window.innerHeight };
    setPath(points);
    setPart(chosen);
    setHover(undefined);
    const version = asked.current;
    requestAnimationFrame(() => input.current?.focus());
    try {
      const text = await invoke<string>("read_circle", { part: chosen });
      if (version === asked.current) setSeen(text.trim());
    } catch (cause) {
      if (version === asked.current) { setSeen(""); setError(errorMessage(cause, "Circle a larger area.")); }
    }
  }

  async function ask(text: string) {
    if (!part || asking) return;
    const version = ++asked.current;
    setAsking(true); setAnswer(""); setError("");
    const onDelta = new Channel<string>(delta => { if (version === asked.current) setAnswer(value => value + delta); });
    try {
      const reply = await invoke<string>("ask_circle", { part, question: text, seen: seen ?? "", onDelta });
      if (version === asked.current) setAnswer(reply);
    } catch (cause) {
      if (version === asked.current) setError(errorMessage(cause, "Start Pip’s local model to ask about this."));
    } finally {
      if (version === asked.current) setAsking(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  const box = part && { left: part.x * 100 + "%", top: part.y * 100 + "%", width: part.width * 100 + "%", height: part.height * 100 + "%" };
  const centre = part ? windowAt(frame?.windows ?? [], part.x + part.width / 2, part.y + part.height / 2) : undefined;
  const onRight = part ? part.x + part.width < 0.62 : true;
  const cardPlace = part && (onRight
    ? { left: `min(calc(${(part.x + part.width) * 100}% + 20px), calc(100% - 380px))`, top: `clamp(16px, ${part.y * 100}%, calc(100% - 420px))` }
    : { left: `max(16px, calc(${part.x * 100}% - 380px))`, top: `clamp(16px, ${part.y * 100}%, calc(100% - 420px))` });
  const shown = hover !== undefined && frame ? frame.windows[hover] : undefined;
  const line = path.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");

  return (
    <div className={"circle-stage" + (part ? " chosen" : "")} onPointerDown={down} onPointerMove={move} onPointerUp={up}>
      {frame && <img className="circle-frame" src={frame.image} alt="" draggable={false} onLoad={() => void invoke("reveal_circle")} />}
      <div className="circle-dim" aria-hidden="true" />
      {box && <div className="circle-spot" style={box} aria-hidden="true" />}
      {shown && !part && <div className="circle-window" style={{ left: shown.x * 100 + "%", top: shown.y * 100 + "%", width: shown.width * 100 + "%", height: shown.height * 100 + "%" }}>
        <span>Click to save · {shown.title}</span>
      </div>}
      <svg className="circle-ink" aria-hidden="true">
        <defs><linearGradient id="pip-ink" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#d9f99d" /><stop offset="1" stopColor="#4f815c" /></linearGradient></defs>
        {line && <path d={line} />}
      </svg>
      <div className="circle-bar" role="toolbar" aria-label="Circle to ask">
        <img src={sproutIcon} alt="" width="22" height="22" />
        <strong>{frame?.mode === "save" ? "Click a window to save it" : "Circle anything to ask"}</strong>
        <span className="circle-hint">{frame?.mode === "save" ? "or circle something to ask" : "or click a window to save it"} · Esc to close</span>
        <button type="button" onClick={() => void save(undefined)} disabled={!frame || saving}>Save whole screen</button>
        <button type="button" className="circle-close" onClick={close} aria-label="Close">✕</button>
      </div>
      {(notice || (error && !part)) && <p className={"circle-toast" + (error && !notice ? " error" : "")} role={notice ? "status" : "alert"}>{notice || error}</p>}
      {part && cardPlace && <section className="circle-card" style={cardPlace} aria-label="Ask about this">
        <header><img src={sproutIcon} alt="" width="20" height="20" /><strong>Pip</strong>
          <button type="button" className="circle-close" onClick={reset} aria-label="Circle something else">✕</button></header>
        <div className="circle-read">
          {seen === null ? <p className="circle-muted" role="status">Reading…</p>
            : seen ? <><p>{seen}</p><button type="button" onClick={() => void navigator.clipboard?.writeText(seen)}>Copy text</button></>
            : <p className="circle-muted">No text here. Ask about the picture.</p>}
        </div>
        <div className="circle-prompts">
          {prompts.map(([label, text]) => <button type="button" key={label} disabled={asking} onClick={() => { setQuestion(text); void ask(text); }}>{label}</button>)}
        </div>
        <form onSubmit={submit}>
          <input ref={input} aria-label="Ask about this" placeholder="Ask about this…" value={question} maxLength={1000}
                 onChange={event => setQuestion(event.target.value)} />
          <button type="submit" disabled={asking} aria-label="Ask">↑</button>
        </form>
        {(answer || asking) && <p className="circle-answer" aria-live="polite">{answer || "Thinking…"}</p>}
        {error && <p className="circle-error" role="alert">{error}</p>}
        <footer>
          <span className="circle-muted">The circled part isn’t saved.</span>
          <button type="button" onClick={() => void save(centre)} disabled={saving}>{centre === undefined ? "Save whole screen" : "Save window"}</button>
        </footer>
      </section>}
    </div>
  );
}
