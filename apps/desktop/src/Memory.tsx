import { useCallback, useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";

type Plugins = { learnkitFound: boolean; learnkitEnabled: boolean; learnkitLocation: string | null };
type Learned = { trigger: string; steps: string[]; uses: number };

const pretty = (tool: string) => tool.replaceAll("_", " ").replace(/^./, first => first.toUpperCase());

/** Where Pip's memory lives. Pip's library is always on; LearnKit is optional and local. */
export function MemorySettings() {
  const [plugins, setPlugins] = useState<Plugins | null>(null);
  const [routines, setRoutines] = useState<Learned[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const check = useCallback(async () => {
    setError("");
    try {
      setPlugins(await invoke<Plugins>("memory_plugins"));
    } catch (cause) {
      setError(errorMessage(cause, "Pip couldn’t check its memory plugins."));
    }
  }, []);
  useEffect(() => { void check(); }, [check]);

  const enabled = plugins?.learnkitEnabled ?? false;
  useEffect(() => {
    if (!enabled) { setRoutines(null); return; }
    let active = true;
    invoke<Learned[]>("learned_routines")
      .then(found => { if (active) setRoutines(found); })
      .catch(() => { if (active) setRoutines(null); });
    return () => { active = false; };
  }, [enabled]);

  async function toggle(on: boolean) {
    setBusy(true);
    setError("");
    try {
      setPlugins(await invoke<Plugins>("set_learnkit", { enabled: on }));
    } catch (cause) {
      setError(errorMessage(cause, "Pip couldn’t change LearnKit."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="settings-card" aria-labelledby="memory-heading">
      <h2 id="memory-heading">Memory</h2>
      <ul className="memory-list">
        <li>
          <strong>Pip library</strong>
          <span>Always on. Your saves, phone shares and the words in them stay on this computer.</span>
        </li>
        <li>
          <label className="memory-toggle">
            <input type="checkbox" checked={enabled} disabled={busy || !plugins?.learnkitFound}
                   onChange={event => void toggle(event.target.checked)} />
            <strong>LearnKit routines</strong>
          </label>
          <span>Learns the steps Pip takes for your requests, such as opening your editor, and recalls them when you ask. It runs on this computer, without an account.</span>
          {plugins && !plugins.learnkitFound && <p className="settings-note">
            Install LearnKit with <code>pipx install "learnkit-ai[coding-agents]"</code>, then{" "}
            <button type="button" className="choose-button" onClick={() => void check()}>Check again</button>
          </p>}
          {enabled && routines && routines.length > 0 && <ol className="routines" aria-label="Learned routines">
            {routines.map(routine => <li key={routine.trigger}>
              <strong>{routine.trigger}</strong> {routine.steps.map(pretty).join(" → ")}
              {routine.uses > 0 && <span className="settings-note"> · used {routine.uses}×</span>}
            </li>)}
          </ol>}
          {enabled && routines?.length === 0 && <p className="settings-note">No routines yet. Ask Pip to open apps or show your sessions, and it learns the steps you repeat.</p>}
        </li>
        <li>
          <strong>Supermemory</strong>
          <span>Optional, in Pip for Windows 0.6 under Connections. Pip Desk doesn’t send anything to it.</span>
        </li>
      </ul>
      {error && <p className="feedback error" role="alert">{error}</p>}
    </section>
  );
}
