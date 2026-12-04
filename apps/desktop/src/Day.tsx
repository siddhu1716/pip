import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";

export type Kind = "task" | "reminder" | "habit" | "note";
export type DayItem = {
  id: string;
  kind: Kind;
  title: string;
  due: number | null;
  done: boolean;
};
export function localDay(date = new Date()) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}
export async function saveDay(
  id: string,
  kind: Kind,
  title: string,
  due: number | null,
) {
  await invoke("save_day_item", { id, kind, title, due });
  window.dispatchEvent(new Event("pip-day"));
}
export function useDay() {
  const [rows, setRows] = useState<DayItem[]>([]),
    [error, setError] = useState("");
  useEffect(() => {
    let live = true,
      version = 0;
    const refresh = async () => {
      const ticket = ++version;
      try {
        const result = await invoke<DayItem[]>("day_items", {
          day: localDay(),
        });
        if (live && ticket === version) {
          setRows(Array.isArray(result) ? result : []);
          setError("");
        }
      } catch (e) {
        if (live && ticket === version)
          setError(errorMessage(e, "Could not load your day."));
      }
    };
    void refresh();
    const timer = setInterval(refresh, 60000);
    window.addEventListener("pip-day", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      live = false;
      clearInterval(timer);
      window.removeEventListener("pip-day", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, []);
  return { rows, error };
}

export function Day({
  rows,
  error,
  initial,
}: {
  rows: DayItem[];
  error: string;
  initial?: { kind: Kind; title: string };
}) {
  const [kind, setKind] = useState<Kind>(initial?.kind ?? "task"),
    [title, setTitle] = useState(initial?.title ?? ""),
    [at, setAt] = useState("");
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [removing, setRemoving] = useState<string | null>(null);
  const saving = useRef(false);
  const act = async (fn: () => Promise<unknown>) => {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    try {
      await fn();
      window.dispatchEvent(new Event("pip-day"));
    } catch (e) {
      setNotice(errorMessage(e, "Could not update your day."));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };
  return (
    <section className="work-column">
      <form
        className="capture-card"
        onSubmit={(e) => {
          e.preventDefault();
          void act(async () => {
            const due =
              kind === "reminder"
                ? Math.floor(new Date(at).getTime() / 1000)
                : null;
            if (
              due !== null &&
              (!Number.isFinite(due) || due <= Date.now() / 1000)
            )
              throw "Choose a future reminder time.";
            await saveDay(crypto.randomUUID(), kind, title, due);
            setTitle("");
            setAt("");
            setNotice("Saved.");
          });
        }}
      >
        <label>
          Item type
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value as Kind)}
          >
            {(["task", "reminder", "habit", "note"] as Kind[]).map((k) => (
              <option value={k} key={k}>
                {k}
              </option>
            ))}
          </select>
        </label>
        <label>
          What would you like to remember?
          <textarea
            required
            maxLength={3000}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        {kind === "reminder" && (
          <label>
            Remind me at
            <input
              required
              type="datetime-local"
              value={at}
              onChange={(e) => setAt(e.target.value)}
            />
          </label>
        )}
        <button className="save-button" disabled={busy || !title.trim()}>
          Save
        </button>
        <p role="status">{notice || error}</p>
      </form>
      {rows.map((r) => (
        <article className="result" key={r.id}>
          <span className="project-tag">{r.kind}</span>
          <h3>{r.title}</h3>
          {r.due !== null && (
            <time>{new Date(r.due * 1000).toLocaleString()}</time>
          )}
          <div className="result-actions">
            {r.kind !== "note" && (
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={r.done}
                  onChange={(e) =>
                    void act(() =>
                      invoke("check_day_item", {
                        id: r.id,
                        day: localDay(),
                        done: e.target.checked,
                      }),
                    )
                  }
                />
                {r.kind === "habit" ? "Done today" : "Done"}
              </label>
            )}
            {removing === r.id ? (
              <>
                <button
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      await invoke("remove_day_item", { id: r.id });
                      setRemoving(null);
                    })
                  }
                >
                  Confirm delete
                </button>
                <button onClick={() => setRemoving(null)}>Keep</button>
              </>
            ) : (
              <button onClick={() => setRemoving(r.id)}>Delete</button>
            )}
          </div>
        </article>
      ))}
    </section>
  );
}

const clockWords: Record<string, number> = {
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  eleven: 11,
  twelve: 12,
};
export function reminderTime(
  raw: string,
  now = new Date(),
): { title: string; due: number | null } | null {
  const match = raw.match(/^remind me (.+)$/i);
  if (!match) return null;
  const body = match[1].replace(/^to\s+/i, "");
  const relative =
    body.match(/^(.*?)\s+in (\d+) (minute|hour|day)s?$/i) ??
    body
      .match(/^in (\d+) (minute|hour|day)s? to (.+)$/i)
      ?.map((s, i, a) => [s, a[3], a[1], a[2]][i]);
  if (relative) {
    const n = Number(relative[2]),
      scale: Record<string, number> = { minute: 60, hour: 3600, day: 86400 };
    if (n > 0 && n <= 36500)
      return {
        title: relative[1],
        due:
          Math.floor(now.getTime() / 1000) +
          n * scale[relative[3].toLowerCase()],
      };
  }
  const suffix = body.match(/^(.+?)\s+(?:(today|tomorrow)\s+)?at (.+)$/i);
  const prefix = body.match(/^(?:(today|tomorrow)\s+)?at (.+?) to (.+)$/i);
  if (!suffix && !prefix) return { title: body, due: null };
  const title = suffix ? suffix[1] : prefix![3],
    day = suffix ? suffix[2] : prefix![1],
    when = suffix ? suffix[3] : prefix![2];
  const t = when
    .toLowerCase()
    .trim()
    .match(/^(\d{1,2}|[a-z]+)(?::([0-5]\d))?\s*(am|pm)?$/);
  if (!t) return { title, due: null };
  let h = clockWords[t[1]] ?? Number(t[1]);
  const min = Number(t[2] ?? 0);
  if (!Number.isInteger(h) || h > 23 || (t[3] && (h < 1 || h > 12)))
    return { title, due: null };
  if (t[3]) h = (h % 12) + (t[3] === "pm" ? 12 : 0);
  const at = new Date(now);
  if (day?.toLowerCase() === "tomorrow") at.setDate(at.getDate() + 1);
  at.setHours(h, min, 0, 0);
  if (at <= now && !day) {
    if (!t[3] && h > 0 && h < 12) at.setHours(h + 12);
    if (at <= now) at.setDate(at.getDate() + 1);
  }
  return { title, due: at > now ? Math.floor(at.getTime() / 1000) : null };
}
