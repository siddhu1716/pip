CREATE TABLE originals (
    id TEXT PRIMARY KEY,
    format TEXT NOT NULL CHECK (format IN ('png', 'jpg')),
    bytes BLOB NOT NULL
) STRICT;

CREATE TABLE captures (
    capture_id INTEGER PRIMARY KEY,
    id TEXT NOT NULL REFERENCES originals(id),
    filename TEXT NOT NULL,
    project TEXT NOT NULL,
    reason TEXT NOT NULL,
    origin TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    search_text TEXT NOT NULL,
    UNIQUE (id, filename, project, reason, origin)
) STRICT;

PRAGMA user_version = 1;
