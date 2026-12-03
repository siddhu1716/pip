CREATE TABLE legacy_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL,
    backup_name TEXT NOT NULL UNIQUE,
    saves INTEGER NOT NULL DEFAULT 0,
    checkpoints INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
) STRICT;
CREATE UNIQUE INDEX legacy_current_source ON legacy_imports(source_key) WHERE active=1;
CREATE TABLE legacy_items (
    import_id INTEGER NOT NULL REFERENCES legacy_imports(id), id TEXT NOT NULL, kind TEXT NOT NULL,
    source TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL, project TEXT NOT NULL,
    ocr TEXT NOT NULL, added TEXT NOT NULL, visited TEXT NOT NULL, analysis TEXT NOT NULL,
    search_text TEXT NOT NULL, PRIMARY KEY(import_id,id)
) STRICT;
CREATE TABLE legacy_origins (
    import_id INTEGER NOT NULL, id TEXT NOT NULL, origin TEXT NOT NULL, recorded_at TEXT NOT NULL,
    PRIMARY KEY(import_id,id,origin),
    FOREIGN KEY(import_id,id) REFERENCES legacy_items(import_id,id) ON DELETE CASCADE
) STRICT;
CREATE TABLE legacy_checkpoint_refs (
    import_id INTEGER NOT NULL REFERENCES legacy_imports(id),
    checkpoint_id TEXT NOT NULL REFERENCES work_checkpoints(id),
    PRIMARY KEY(import_id,checkpoint_id)
) STRICT;
CREATE TABLE legacy_owned_checkpoints (
    checkpoint_id TEXT PRIMARY KEY REFERENCES work_checkpoints(id) ON DELETE CASCADE
) STRICT;
CREATE TABLE legacy_focus_refs (
    import_id INTEGER PRIMARY KEY REFERENCES legacy_imports(id),
    focus_id TEXT NOT NULL REFERENCES work_focus(id)
) STRICT;

