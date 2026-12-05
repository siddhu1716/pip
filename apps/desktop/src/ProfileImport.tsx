import { useEffect, useRef, useState } from "react";
import { errorMessage } from "./library";
import { phoneInbox, profile } from "./work";
import type { ImportSummary, LegacyItem } from "./work";

export function ImportedSave({ item, query, fromPhone = false }: { item: LegacyItem; query: string; fromPhone?: boolean }) {
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const kind = item.kind.toLowerCase();
  const term = query.trim().toLowerCase();
  const fields: [string, string][] = [
    ["title", item.title], [kind === "note" ? "note text" : "source", item.source],
    ["reason", item.note], ["project", item.project], [kind === "presentation" ? "slide text" : kind === "video" ? "clip transcript" : "text in image", item.ocr], ["analysis", item.analysis],
    ...item.origins.map(({ origin }): [string, string] => ["origin", origin]),
  ];
  const matches = term ? [...new Set(fields.filter(([, value]) => value.toLowerCase().includes(term)).map(([name]) => name))] : [];
  const media = kind === "image" || kind === "video" || kind === "presentation";
  const link = kind === "link" && /^https?:\/\//i.test(item.source);
  async function open() {
    setOpening(true); setError("");
    try {
      if (fromPhone) await phoneInbox.open(item.id);
      else await (link ? profile.openLink(item.importId, item.id) : profile.open(item.importId, item.id));
    }
    catch (cause) { setError(errorMessage(cause, "Couldn’t open this saved item.")); }
    finally { setOpening(false); }
  }
  return <article className="result imported-save">
    <div className="result-top">
      <span className="project-tag">{item.project || "Unassigned"}</span>
      {item.added ? <time>{item.added}</time> : <small className="quiet">Original date unknown</small>}
    </div>
    <h3>{item.title || item.source}</h3>
    {item.source && item.source !== item.title && <p className="source-text">{item.source}</p>}
    {item.note && <p className="item-note">{item.note}</p>}
    <div className="import-origins"><strong>{item.kind}</strong>
      {item.topic && item.topic !== "unclassified" && <span>{item.topic}</span>}
      {item.origins.map(({ origin, recordedAt }, index) => <span key={index}>
        <span>{origin}</span>{recordedAt && <time>{recordedAt}</time>}
      </span>)}
    </div>
    {(item.ocr || item.analysis) && <details className="legacy-details"><summary>Saved details</summary>
      {item.ocr && <p>{item.ocr}</p>}{item.analysis && <p>{item.analysis}</p>}
    </details>}
    {(media || link || matches.length > 0) && <div className="result-actions">
      {matches.length > 0 && <span className="match">Matched {new Intl.ListFormat(undefined, { type: "conjunction" }).format(matches)}</span>}
      {(media || link) && <button type="button" disabled={opening} onClick={open}>{link ? "Open link" : "Open original"}</button>}
    </div>}
    {error && <p className="feedback error" role="alert">{error}</p>}
  </article>;
}

export function ImportedLibrary({ revision, fromPhone = false }: { revision: number; fromPhone?: boolean }) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<LegacyItem[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let current = true;
    setItems(null); setError("");
    const timer = window.setTimeout(async () => {
      try {
        const rows = await (fromPhone ? phoneInbox : profile).search(query.trim());
        if (current) setItems(rows);
      } catch (cause) {
        if (current) setError(errorMessage(cause, "Couldn’t search your saved items."));
      }
    }, query.trim() ? 140 : 0);
    return () => { current = false; window.clearTimeout(timer); };
  }, [revision, query, retry, fromPhone]);
  return <section className="library" aria-labelledby="imported-title">
    <div className="section-heading"><h2 id="imported-title">{fromPhone ? "Received items" : "Imported saves"}</h2>
      {items && <span className="count" aria-label={items.length + " results"}>{items.length}</span>}
    </div>
    <label htmlFor="imported-search" className="search-field">
      <span className="search-icon" aria-hidden="true" /><span className="sr-only">{fromPhone ? "Search phone shares" : "Search imported saves"}</span>
      <input id="imported-search" type="search" value={query} placeholder={fromPhone ? "Search a slide, screenshot or caption" : "Search your old Pip saves"} onChange={e => setQuery(e.target.value)} />
    </label>
    {error ? <div className="search-error"><p role="alert">{error}</p><button type="button" className="choose-button" onClick={() => setRetry(x => x + 1)}>Try again</button></div>
      : items === null ? <p className="working" role="status">Looking for saves…</p>
      : items.length ? <div className="results">{items.map(item => <ImportedSave key={item.importId + ":" + item.id} item={item} query={query} fromPhone={fromPhone} />)}</div>
      : <div className="empty-state" role="status"><h3>{fromPhone ? "No matching phone shares" : "No imported saves found"}</h3>
        <p>{query.trim() ? "Try another detail from the item." : fromPhone ? "Share a screenshot or link to Pip from your phone." : "Choose an old Pip profile to bring your saves here."}</p></div>}
    {fromPhone && <button type="button" className="choose-button" onClick={() => setRetry(x => x + 1)}>Refresh inbox</button>}
  </section>;
}

export function ProfileImport() {
  const [latest, setLatest] = useState<ImportSummary | null>(null);
  const [retainedBackup, setRetainedBackup] = useState("");
  const [ready, setReady] = useState(false);
  const [confirm, setConfirm] = useState<"import" | "rollback" | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [revision, setRevision] = useState(0);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const importButton = useRef<HTMLButtonElement>(null);
  const undoButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    let current = true;
    setReady(false);
    profile.latest().then(value => {
      if (current) { setLatest(value); setReady(true); }
    }).catch(cause => {
      if (current) setError(errorMessage(cause, "Couldn’t read import history."));
    });
    return () => { current = false; };
  }, [refresh]);
  useEffect(() => { if (confirm) cancelButton.current?.focus(); }, [confirm]);

  function begin(action: "import" | "rollback") {
    setError(""); setMessage(""); setConfirm(action);
  }
  function cancel() {
    const trigger = confirm === "import" ? importButton : undoButton;
    setConfirm(null);
    requestAnimationFrame(() => trigger.current?.focus());
  }
  async function proceed() {
    const action = confirm;
    setConfirm(null); setBusy(true);
    try {
      if (action === "import") {
        const result = await profile.import();
        if (result) { setRetainedBackup(""); setLatest(result); setMessage("Profile imported."); }
        else setMessage("Folder selection cancelled.");
      } else if (action === "rollback" && latest) {
        await profile.rollback(latest.id);
        setMessage("Import rolled back.");
        setRetainedBackup(latest.backupName);
        setLatest(null);
        setRefresh(x => x + 1);
      }
    } catch (cause) { setError(errorMessage(cause, "Couldn’t complete the profile change. Try again.")); }
    finally { setBusy(false); setRevision(x => x + 1); }
  }
  return <div className="workspace">
    <section className="capture-card import-card" aria-labelledby="bring-profile-title">
      <div className="section-heading"><h2 id="bring-profile-title">Bring your old profile</h2></div>
      <p className="quiet">Choose the folder that holds your old Pip library.</p>
      <button ref={importButton} type="button" className="save-button" disabled={!ready || busy || !!confirm} onClick={() => begin("import")}>Choose old Pip folder</button>
      {latest && <div className="import-history">
        <h3>Latest import</h3><p>{latest.saves} {latest.saves === 1 ? "save" : "saves"} · {latest.checkpoints} {latest.checkpoints === 1 ? "checkpoint" : "checkpoints"}</p>
        <p className="backup-name">Local backup <strong>{latest.backupName}</strong></p>
        <button ref={undoButton} type="button" className="choose-button" disabled={busy || !!confirm || !ready} onClick={() => begin("rollback")}>Undo import</button>
      </div>}
      {confirm && <section className="confirmation" aria-labelledby="confirm-title" onKeyDown={e => { if (e.key === "Escape") cancel(); }}>
        <h3 id="confirm-title">{confirm === "import" ? "Import this profile?" : "Undo the latest import?"}</h3>
        <p>{confirm === "import"
          ? "Pip keeps a full backup of the old database on this device. It can include old settings and pairing records. Pip imports only saved items, checkpoints and associated focus history."
          : "Pip removes records added by this import. Your local backup and work saved separately stay on this device."}</p>
        <div className="confirm-actions">
          <button ref={cancelButton} type="button" className="choose-button" onClick={cancel}>Cancel</button>
          <button type="button" className="choose-button confirm-button" onClick={proceed}>{confirm === "import" ? "Confirm import" : "Confirm rollback"}</button>
        </div>
      </section>}
      {busy && <p className="feedback" role="status">Updating this profile…</p>}
      {message && <p className="feedback" role="status">{message}</p>}
      {retainedBackup && <p className="backup-name">Retained local backup <strong>{retainedBackup}</strong></p>}
      {error && <p className="feedback error" role="alert">{error}</p>}
      {error && !ready && <button type="button" className="choose-button" onClick={() => { setError(""); setRefresh(x => x + 1); }}>Reload import history</button>}
    </section>
    <ImportedLibrary revision={revision} />
  </div>;
}
