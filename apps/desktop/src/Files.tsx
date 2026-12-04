import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";
type Folder = { id: number; path: string };
type FileRow = { id: number; name: string; path: string; caption: string };
type Progress = { id: number; indexed: boolean; error: string | null };

export function Files({
  initial = "",
  onlyPhotos = false,
}: {
  initial?: string;
  onlyPhotos?: boolean;
}) {
  const [query, setQuery] = useState(initial),
    [photos, setPhotos] = useState(onlyPhotos),
    [folders, setFolders] = useState<Folder[]>([]),
    [rows, setRows] = useState<FileRow[]>([]);
  const [revision, bump] = useState(0),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [reading, setReading] = useState(false);
  const active = useRef(true),
    job = useRef(0);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      job.current++;
    };
  }, []);
  useEffect(() => {
    let live = true;
    void invoke<Folder[]>("search_folders")
      .then((r) => {
        if (live) setFolders(r);
      })
      .catch((e) => {
        if (live) setNotice(String(e));
      });
    return () => {
      live = false;
    };
  }, [revision]);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      void invoke<FileRow[]>("find_files", { query, photos })
        .then((r) => {
          if (live) setRows(r);
        })
        .catch((e) => {
          if (live) setNotice(String(e));
        });
    }, 120);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [revision, query, photos]);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setNotice("");
    try {
      await fn();
      if (active.current) bump((v) => v + 1);
    } catch (e) {
      if (active.current)
        setNotice(errorMessage(e, "Could not search the folder."));
    } finally {
      if (active.current) setBusy(false);
    }
  };
  const read = async (folder: number) => {
    const token = ++job.current;
    setReading(true);
    let after = 0,
      count = 0,
      skipped = 0;
    try {
      while (active.current && job.current === token) {
        const r = await invoke<Progress | null>("describe_next_photo", {
          folder,
          after,
        });
        if (!r) break;
        after = r.id;
        if (r.indexed) count++;
        else skipped++;
        if (active.current && job.current === token)
          setNotice(`Read ${count} photos. Skipped ${skipped}.`);
      }
      if (active.current && job.current === token)
        setNotice(`Finished. Read ${count} photos. Skipped ${skipped}.`);
    } catch (e) {
      if (active.current && job.current === token)
        setNotice(errorMessage(e, "Local vision unavailable."));
    } finally {
      if (active.current) {
        setReading(false);
        bump((v) => v + 1);
      }
    }
  };
  return (
    <section className="work-column">
      <div className="capture-card">
        <label>
          Find files
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="File name or photo description"
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={photos}
            onChange={(e) => setPhotos(e.target.checked)}
          />{" "}
          Photos only
        </label>
        <button
          disabled={busy || reading}
          onClick={() => void act(() => invoke("choose_search_folder"))}
        >
          Add search folder
        </button>
        {folders.map((f) => (
          <div className="result" key={f.id}>
            <strong>{f.path}</strong>
            <div className="result-actions">
              <button
                disabled={busy || reading}
                onClick={() =>
                  void act(() => invoke("refresh_search_folder", { id: f.id }))
                }
              >
                Refresh files
              </button>
              <button
                disabled={busy || reading}
                onClick={() => void read(f.id)}
              >
                Index photo contents locally
              </button>
              <button
                disabled={busy || reading}
                onClick={() =>
                  void act(() => invoke("forget_search_folder", { id: f.id }))
                }
              >
                Remove from search
              </button>
            </div>
          </div>
        ))}
        {reading && (
          <button
            onClick={() => {
              job.current++;
              setNotice("Stopping after the current photo.");
            }}
          >
            Stop indexing
          </button>
        )}
        <p role="status">{notice}</p>
      </div>
      {rows.map((r) => (
        <article key={r.id} className="result">
          <h3>{r.name}</h3>
          <p>{r.path}</p>
          {r.caption && <p>{r.caption}</p>}
          <button
            onClick={() =>
              void act(() => invoke("reveal_found_file", { id: r.id }))
            }
          >
            Show in folder
          </button>
        </article>
      ))}
      {!rows.length && (
        <p>
          {folders.length
            ? "No matching files."
            : "Choose a folder to search its files."}
        </p>
      )}
    </section>
  );
}
