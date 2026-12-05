//! Imports a user-selected full desktop profile. The durable backup is separate
//! from the allowlisted data available to the Desk.
use super::{Library, LibraryError, Result};
use rusqlite::{
    params, Connection, OpenFlags, OptionalExtension, Row, Transaction, TransactionBehavior,
};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    collections::HashSet,
    fs::{self, File},
    io::{self, Read, Write},
    path::{Path, PathBuf},
};
use tempfile::{Builder, NamedTempFile};

mod checkpoints;
pub mod phone;

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportSummary {
    pub id: i64,
    pub saves: i64,
    pub checkpoints: i64,
    pub backup_name: String,
}
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SourceEvent {
    pub origin: String,
    pub recorded_at: String,
}
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LegacyItem {
    pub import_id: i64,
    pub id: String,
    pub kind: String,
    pub source: String,
    pub title: String,
    pub note: String,
    pub project: String,
    pub ocr: String,
    pub added: String,
    pub visited: String,
    pub analysis: String,
    pub origins: Vec<SourceEvent>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub topic: Option<String>,
}
fn summary(r: &Row<'_>) -> rusqlite::Result<ImportSummary> {
    Ok(ImportSummary {
        id: r.get(0)?,
        saves: r.get(1)?,
        checkpoints: r.get(2)?,
        backup_name: r.get(3)?,
    })
}
fn item(r: &Row<'_>) -> rusqlite::Result<LegacyItem> {
    Ok(LegacyItem {
        import_id: 0,
        id: r.get(0)?,
        kind: r.get(1)?,
        source: r.get(2)?,
        title: r.get(3)?,
        note: r.get(4)?,
        project: r.get(5)?,
        ocr: r.get(6)?,
        added: r.get(7)?,
        visited: r.get(8)?,
        analysis: r.get(9)?,
        origins: vec![],
        topic: None,
    })
}
fn error(message: impl Into<String>) -> LibraryError {
    LibraryError::Migration(message.into())
}
fn digest_ok(id: &str) -> bool {
    id.len() == 64
        && id
            .bytes()
            .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
}
fn safe_child(root: &Path, name: &str) -> Result<PathBuf> {
    let p = Path::new(name);
    if p.file_name() != Some(p.as_os_str())
        || p.components().count() != 1
        || name.contains(['/', '\\', ':'])
    {
        return Err(error("Unexpected path in the legacy profile."));
    }
    let path = root.join(name);
    if fs::symlink_metadata(&path)?.file_type().is_symlink() || path.canonicalize()? != path {
        return Err(error(format!(
            "Pip cannot follow a linked file or folder named {name}."
        )));
    }
    Ok(path)
}
fn directory(root: &Path, name: &str) -> Result<PathBuf> {
    match fs::create_dir(root.join(name)) {
        Ok(()) => {}
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
        Err(e) => return Err(e.into()),
    }
    let dir = safe_child(root, name)?;
    if !dir.is_dir() {
        return Err(error(format!("Expected a directory named {name}.")));
    }
    Ok(dir)
}
fn columns(db: &Connection, name: &str) -> Result<HashSet<String>> {
    // Callers supply fixed table names. Views and virtual tables cannot stand in for data tables.
    let kind: Option<String> = db
        .query_row(
            "SELECT type FROM pragma_table_list WHERE schema='main' AND name=?1",
            [name],
            |r| r.get(0),
        )
        .optional()?;
    match kind.as_deref() {
        None => return Ok(HashSet::new()),
        Some("table") => {}
        _ => return Err(error(format!("Unsupported legacy table {name}."))),
    }
    let mut q = db.prepare("SELECT name FROM pragma_table_info(?1)")?;
    let result = q
        .query_map([name], |row| row.get(0))?
        .collect::<rusqlite::Result<_>>()?;
    Ok(result)
}
fn require(cols: &HashSet<String>, names: &[&str]) -> Result<()> {
    if let Some(name) = names.iter().find(|s| !cols.contains(**s)) {
        return Err(error(format!(
            "The legacy profile is missing the expected field {name}."
        )));
    }
    Ok(())
}
fn optional(cols: &HashSet<String>, name: &str) -> String {
    if cols.contains(name) {
        format!("coalesce({name},'')")
    } else {
        "''".into()
    }
}
fn media_name(data: &LegacyItem) -> Result<&str> {
    let ext = data.source.strip_prefix(&data.id).unwrap_or("");
    let valid = match data.kind.as_str() {
        "Image" => matches!(
            ext,
            ".png" | ".jpg" | ".jpeg" | ".bmp" | ".gif" | ".webp" | ".heic" | ".heif"
        ),
        "Video" => matches!(ext, ".mov" | ".mp4" | ".m4v" | ".webm"),
        "Presentation" => matches!(ext, ".ppt" | ".pptx"),
        _ => false,
    };
    if !digest_ok(&data.id) || !valid {
        return Err(error(format!(
            "Unexpected media filename for {}.",
            data.title
        )));
    }
    Ok(&data.source)
}
fn checked_link(url: &str) -> Result<()> {
    let parsed =
        url::Url::parse(url).map_err(|_| error("This saved link is not a valid web address."))?;
    if !url
        .to_ascii_lowercase()
        .starts_with(&format!("{}://", parsed.scheme()))
        || url != url.trim()
        || !matches!(parsed.scheme(), "http" | "https")
        || !parsed.has_host()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
        || url.contains('\\')
        || url.chars().any(char::is_control)
    {
        return Err(error(
            "Only HTTP or HTTPS links without embedded credentials can be opened.",
        ));
    }
    Ok(())
}
fn copy_verified(path: &Path, mut writer: impl Write, id: &str) -> Result<()> {
    let mut file = File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err(error("The original must be a regular file."));
    }
    let mut hash = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
        writer.write_all(&buf[..n])?;
    }
    if format!("{:x}", hash.finalize()) != id {
        return Err(error("The file does not match its saved content hash."));
    }
    Ok(())
}
fn read_only(path: &Path) -> Result<Connection> {
    let db = Connection::open_with_flags(
        path,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NOFOLLOW,
    )?;
    db.execute_batch("PRAGMA trusted_schema=OFF; PRAGMA query_only=ON;")?;
    Ok(db)
}
fn validate_db(db: &Connection) -> Result<()> {
    let result: String = db.query_row("PRAGMA integrity_check", [], |r| r.get(0))?;
    if result != "ok" {
        return Err(error("The SQLite database failed its integrity check."));
    }
    if db.prepare("PRAGMA foreign_key_check")?.exists([])? {
        return Err(error(
            "The SQLite database contains a broken foreign key reference.",
        ));
    }
    Ok(())
}

impl Library {
    /// Read only the named session links from active, user-imported backups.
    pub fn legacy_cli_links(&self, provider: &str) -> Result<Vec<(String, String, String)>> {
        let db = self.connect(false)?;
        let mut query =
            db.prepare("SELECT backup_name FROM legacy_imports WHERE active=1 ORDER BY id")?;
        let names = query
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut links = Vec::new();
        for name in names {
            let root = safe_child(&self.root, "legacy-backups")?;
            let dir = safe_child(&root, &name)?;
            let backup = read_only(&safe_child(&dir, "journal.sqlite")?)?;
            if !backup.table_exists(None, "settings")? {
                continue;
            }
            let value=backup.query_row("SELECT value FROM settings WHERE key='cli_sessions' AND length(value)<=1048576",[],|r|r.get::<_,String>(0)).optional()?;
            let Some(map) = value.and_then(|v| {
                serde_json::from_str::<std::collections::BTreeMap<String, [String; 3]>>(&v).ok()
            }) else {
                continue;
            };
            for (label, [agent, folder, identifier]) in map {
                if agent == provider
                    && !identifier.is_empty()
                    && identifier.len() <= 256
                    && label.len() <= 240
                    && folder.len() <= 32768
                {
                    links.push((label, folder, identifier));
                }
            }
        }
        Ok(links)
    }
    pub fn latest_legacy_import(&self) -> Result<Option<ImportSummary>> {
        Ok(self.connect(false)?.query_row("SELECT id,saves,checkpoints,backup_name FROM legacy_imports WHERE active=1 ORDER BY id DESC LIMIT 1",[],summary).optional()?)
    }
    pub fn import_legacy_profile(&self, from: &Path) -> Result<ImportSummary> {
        if fs::symlink_metadata(from)?.file_type().is_symlink() {
            return Err(error("Choose the actual legacy profile folder."));
        }
        let source = from.canonicalize()?;
        if source.starts_with(&self.root) || self.root.starts_with(&source) {
            return Err(error(
                "Choose a legacy profile separate from the current Desk profile.",
            ));
        }
        let key = format!(
            "{:x}",
            Sha256::digest(source.as_os_str().as_encoded_bytes())
        );
        // A database write lock serializes imports, undo and normal saves across processes.
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if let Some(done)=tx.query_row("SELECT id,saves,checkpoints,backup_name FROM legacy_imports WHERE source_key=?1 AND active=1",[&key],summary).optional()?{return Ok(done)}
        let journal = safe_child(&source, "journal.sqlite").map_err(|_| {
            error("Choose a legacy profile folder containing a regular journal.sqlite file.")
        })?;
        for name in [
            "journal.sqlite-wal",
            "journal.sqlite-shm",
            "journal.sqlite-journal",
        ] {
            if fs::symlink_metadata(source.join(name)).is_ok() {
                safe_child(&source, name)?;
            }
        }
        let src = read_only(&journal)?;
        let backups = directory(&self.root, "legacy-backups")?;
        cleanup(&self.root, &tx)?;
        let staged = Builder::new().prefix("profile-").tempdir_in(&backups)?;
        let name = staged
            .path()
            .file_name()
            .unwrap()
            .to_string_lossy()
            .into_owned();
        fs::write(staged.path().join(".pip-import"), &name)?;
        let live_root = directory(&self.root, "legacy-media")?;
        let live = Builder::new()
            .prefix(&name)
            .rand_bytes(0)
            .tempdir_in(&live_root)?;
        fs::write(live.path().join(".pip-import"), &name)?;
        let snapshot = staged.path().join("journal.sqlite");
        src.backup(rusqlite::MAIN_DB, &snapshot, rusqlite::backup::NO_PROGRESS)?;
        let backup = read_only(&snapshot)?;
        validate_db(&backup)?;
        if ["saves", "project_checkpoint", "events", "settings"]
            .iter()
            .map(|name| columns(&backup, name))
            .collect::<Result<Vec<_>>>()?
            .iter()
            .all(HashSet::is_empty)
        {
            return Err(error("The selected database is not a legacy Pip profile."));
        }
        tx.execute(
            "INSERT INTO legacy_imports(source_key,backup_name) VALUES(?1,?2)",
            params![key, name],
        )?;
        let id = tx.last_insert_rowid();
        let saves = import_items(&backup, &tx, id, &source, staged.path(), live.path())? as i64;
        let checkpoints = checkpoints::import(&backup, &tx, id, &key)? as i64;
        tx.execute(
            "UPDATE legacy_imports SET saves=?1, checkpoints=?2 WHERE id=?3",
            params![saves, checkpoints, id],
        )?;
        validate_db(&tx)?;
        drop(backup);
        // A verified backup owns its lifetime independently of the Desk database.
        // If the process stops after this rename, the user can still restore the snapshot.
        fs::rename(
            staged.path().join(".pip-import"),
            staged.path().join(".pip-backup"),
        )?;
        // An ordinary commit error still removes both temporary directories.
        tx.commit()?;
        let _ = staged.keep();
        let _ = live.keep();
        Ok(ImportSummary {
            id,
            saves,
            checkpoints,
            backup_name: name,
        })
    }
    pub fn search_legacy_items(&self, query: &str) -> Result<Vec<LegacyItem>> {
        let mut db = self.connect(false)?;
        let tx = db.transaction()?;
        let (filter, words) = super::search_words(query, "search_text");
        let mut stmt=tx.prepare(&format!("SELECT id,kind,source,title,note,project,ocr,added,visited,analysis,import_id
              FROM legacy_items WHERE 1{filter} ORDER BY julianday(added) DESC,import_id DESC,id LIMIT 100"))?;
        let mut origins=tx.prepare("SELECT origin,recorded_at FROM legacy_origins WHERE import_id=?1 AND id=?2 ORDER BY recorded_at,origin")?;
        let mut out = Vec::new();
        for row in stmt.query_map(rusqlite::params_from_iter(&words), |r| {
            Ok((r.get::<_, i64>(10)?, item(r)?))
        })? {
            let (batch, mut data) = row?;
            data.import_id = batch;
            data.origins = origins
                .query_map(params![batch, &data.id], |r| {
                    Ok(SourceEvent {
                        origin: r.get(0)?,
                        recorded_at: r.get(1)?,
                    })
                })?
                .collect::<rusqlite::Result<_>>()?;
            out.push(data);
        }
        Ok(out)
    }
    pub fn legacy_link(&self, import_id: i64, id: &str) -> Result<String> {
        let link = self
            .connect(false)?
            .query_row(
                "SELECT source FROM legacy_items WHERE id=?1 AND import_id=?2 AND kind='Link'",
                params![id, import_id],
                |r| r.get::<_, String>(0),
            )
            .optional()?
            .ok_or_else(|| error("This saved link is unavailable."))?;
        checked_link(&link)?;
        Ok(link)
    }
    pub fn legacy_original(&self, import_id: i64, id: &str) -> Result<PathBuf> {
        let db = self.connect(false)?;
        let (data,batch)=db.query_row("SELECT i.id,kind,source,title,note,project,ocr,added,visited,analysis,backup_name
            FROM legacy_items i JOIN legacy_imports b ON b.id=i.import_id WHERE i.id=?1 AND i.import_id=?2 AND kind IN ('Image','Video','Presentation')",
            params![id,import_id],|r|Ok((item(r)?,r.get::<_,String>(10)?))).optional()?.ok_or_else(||error("This saved original is unavailable."))?;
        let name = media_name(&data)?;
        let backups = safe_child(&self.root, "legacy-media")?;
        let dir = safe_child(&backups, &batch)?;
        let view = directory(&dir, "view")?;
        let original = safe_child(&safe_child(&dir, "saved-media")?, name)
            .map_err(|_| error(format!("Cannot find the managed original {}.", data.title)))?;
        viewer_copy(&view, &original, name, id)
    }
}

fn viewer_copy(view: &Path, original: &Path, name: &str, id: &str) -> Result<PathBuf> {
    let output = view.join(name);
    if fs::symlink_metadata(&output).is_ok() {
        let local = safe_child(&view, name)?;
        if copy_verified(&local, io::sink(), id).is_ok() {
            return Ok(local);
        }
    }
    let mut tmp = NamedTempFile::new_in(&view)?;
    copy_verified(original, &mut tmp, id)?;
    tmp.as_file().sync_all()?;
    tmp.persist(&output).map_err(|e| e.error)?;
    Ok(output)
}

impl Library {
    pub fn rollback_legacy_import(&self, id: i64) -> Result<()> {
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        // A repeated undo is idempotent and cannot target another import.
        tx.execute("DELETE FROM legacy_items WHERE import_id=?1", [id])?;
        checkpoints::undo(&tx, id)?;
        tx.execute("UPDATE legacy_imports SET active=0 WHERE id=?1", [id])?;
        tx.commit()?;
        let cleanup_tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        cleanup(&self.root, &cleanup_tx)?;
        cleanup_tx.commit()?;
        Ok(())
    }
}

fn import_items(
    src: &Connection,
    dst: &Transaction<'_>,
    batch: i64,
    source: &Path,
    backup: &Path,
    live: &Path,
) -> Result<usize> {
    let cols = columns(src, "saves")?;
    if cols.is_empty() {
        return Ok(0);
    }
    require(&cols, &["id", "kind", "source"])?;
    let extra = [
        "title", "note", "project", "ocr", "added", "visited", "analysis",
    ]
    .map(|n| optional(&cols, n))
    .join(",");
    let mut query = src.prepare(&format!("SELECT id,kind,source,{extra} FROM saves"))?;
    let provenance = columns(src, "source_event")?;
    if !provenance.is_empty() {
        require(&provenance, &["artefact", "origin", "recorded_at"])?;
    }
    let dest_media = directory(backup, "saved-media")?;
    let active_media = directory(live, "saved-media")?;
    let mut count = 0;
    for entry in query.query_map([], item)? {
        let data = entry?;
        if !digest_ok(&data.id) {
            return Err(error(format!("Invalid saved identity for {}.", data.title)));
        }
        match data.kind.as_str() {
            "Image" | "Video" | "Presentation" => {
                let name = media_name(&data)?;
                let attempt = (|| -> Result<()> {
                    let media = safe_child(source, "saved-media")?;
                    let file = safe_child(&media, name)?;
                    let mut dest = File::create_new(dest_media.join(name))?;
                    copy_verified(&file, &mut dest, &data.id)?;
                    dest.sync_all()?;
                    // Keep normal Desk access independent from a removable safety backup.
                    let mut active = File::create_new(active_media.join(name))?;
                    copy_verified(&dest_media.join(name), &mut active, &data.id)?;
                    active.sync_all()?;
                    Ok(())
                })();
                attempt.map_err(|e| {
                    error(format!("Could not back up {} ({name}). {e}", data.title))
                })?;
            }
            "Link" => checked_link(&data.source)?,
            "Note" => {
                if format!(
                    "{:x}",
                    Sha256::digest([b"note\0".as_slice(), data.source.as_bytes()].concat())
                ) != data.id
                {
                    return Err(error(format!(
                        "The note {} does not match its saved identity.",
                        data.title
                    )));
                }
            }
            _ => return Err(error(format!("Unsupported saved item type {}.", data.kind))),
        }
        let mut search = [
            &data.title,
            &data.source,
            &data.note,
            &data.project,
            &data.ocr,
            &data.analysis,
        ]
        .map(|s| s.as_str())
        .join("\n");
        let mut origins = Vec::new();
        if !provenance.is_empty() {
            let mut q=src.prepare_cached("SELECT origin,recorded_at FROM source_event WHERE artefact=?1 ORDER BY recorded_at,origin")?;
            origins = q
                .query_map([&data.id], |r| {
                    Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
                })?
                .collect::<rusqlite::Result<_>>()?;
        }
        if origins.is_empty() {
            origins.push(("Pip".to_owned(), data.added.clone()));
        }
        for (origin, _) in &origins {
            search.push('\n');
            search.push_str(origin);
        }
        dst.execute(
            "INSERT INTO legacy_items VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12)",
            params![
                batch,
                data.id,
                data.kind,
                data.source,
                data.title,
                data.note,
                data.project,
                data.ocr,
                data.added,
                data.visited,
                data.analysis,
                search.to_lowercase()
            ],
        )?;
        for (origin, at) in origins {
            dst.execute(
                "INSERT INTO legacy_origins VALUES(?1,?2,?3,?4)",
                params![batch, data.id, origin, at],
            )?;
        }
        count += 1;
    }
    Ok(count)
}

/// Called inside the destination write transaction, so staged trees owned by a live importer cannot be collected.
pub(crate) fn cleanup(root: &Path, db: &Connection) -> Result<()> {
    for (parent_name, is_active_media) in [("legacy-backups", false), ("legacy-media", true)] {
        if !root.join(parent_name).try_exists()? {
            continue;
        }
        let parent = safe_child(root, parent_name)?;
        for entry in fs::read_dir(&parent)? {
            let entry = entry?;
            let name = entry.file_name().to_string_lossy().into_owned();
            if !name.starts_with("profile-") || !entry.file_type()?.is_dir() {
                continue;
            }
            let dir = safe_child(&parent, &name)?;
            if !is_active_media && fs::symlink_metadata(dir.join(".pip-backup")).is_ok() {
                continue;
            }
            let marker = dir.join(".pip-import");
            if !marker.try_exists()? {
                continue;
            }
            let marker = safe_child(&dir, ".pip-import")?;
            if fs::metadata(&marker)?.len() != name.len() as u64
                || fs::read_to_string(marker)? != name
            {
                continue;
            }
            let active: Option<bool> = db
                .query_row(
                    "SELECT active FROM legacy_imports WHERE backup_name=?1",
                    [&name],
                    |r| r.get(0),
                )
                .optional()?;
            if active.is_none() || (is_active_media && active == Some(false)) {
                match remove_owned_tree(&dir) {
                    Ok(()) => {}
                    Err(e) if e.kind() == io::ErrorKind::PermissionDenied => {} // Retry when the viewer releases its copy.
                    Err(e) => return Err(e.into()),
                }
            }
        }
    }
    Ok(())
}

fn remove_owned_tree(dir: &Path) -> io::Result<()> {
    // Keep the marker until all data is gone so a locked viewer can be retried.
    for child in fs::read_dir(dir)? {
        let child = child?;
        if child.file_name() == ".pip-import" {
            continue;
        }
        if child.file_type()?.is_dir() {
            fs::remove_dir_all(child.path())?
        } else {
            fs::remove_file(child.path())?
        }
    }
    fs::remove_file(dir.join(".pip-import"))?;
    fs::remove_dir(dir)
}
