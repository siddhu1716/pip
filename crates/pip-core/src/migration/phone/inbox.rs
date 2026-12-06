//! Pip Desk's writer for the paired phone library. It follows the rules of the Python
//! transports in saved_items.py, retrieval.py and phone_learning.py, so a resent capture
//! keeps its save and either side reads what the other wrote.
use super::{search, LegacyItem};
use crate::migration::{columns, digest_ok, directory, error};
use crate::{LibraryError, Result};
use rusqlite::{
    params, Connection, OpenFlags, OptionalExtension, Transaction, TransactionBehavior,
};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, Read, Write},
    net::{Ipv4Addr, Ipv6Addr},
    path::{Path, PathBuf},
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tempfile::{Builder, NamedTempFile};

/// The collection the Python transports give phone shares.
const COLLECTION: &str = "AIML";
/// Origins whose saves wait for local text extraction and topic suggestions.
const PHONE_ORIGINS: [&str; 3] = ["iMessage", "Telegram", "Phone app"];
const IMAGES: [&str; 8] = [
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".heic", ".heif",
];
const VIDEOS: [&str; 4] = [".mov", ".mp4", ".m4v", ".webm"];
const SEARCHED: [&str; 6] = ["title", "note", "project", "ocr", "analysis", "source"];
/// Characters whose compatibility form contains / ? # @ or :, which Python's urlsplit refuses in a host.
const NFKC_DELIMITERS: [char; 19] = [
    '\u{2047}', '\u{2048}', '\u{2049}', '\u{2100}', '\u{2101}', '\u{2105}', '\u{2106}', '\u{2a74}',
    '\u{fe13}', '\u{fe16}', '\u{fe55}', '\u{fe56}', '\u{fe5f}', '\u{fe6b}', '\u{ff03}', '\u{ff0f}',
    '\u{ff1a}', '\u{ff1f}', '\u{ff20}',
];

// The statements below repeat the Python setup in its order. A test compares the result.
const LIBRARY: &str = "
    CREATE TABLE IF NOT EXISTS saves (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL,
        title TEXT NOT NULL, note TEXT NOT NULL, project TEXT NOT NULL,
        ocr TEXT NOT NULL, added TEXT NOT NULL, visited TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS inbox_files (
        path TEXT PRIMARY KEY, size INTEGER NOT NULL, modified INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS daily_save (
        project TEXT PRIMARY KEY, day TEXT NOT NULL,
        pick TEXT NOT NULL REFERENCES saves(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS media_queue(id TEXT PRIMARY KEY, next_try REAL DEFAULT 0, attempts INTEGER DEFAULT 0);";
const ANALYSIS: &str = "ALTER TABLE saves ADD COLUMN analysis TEXT NOT NULL DEFAULT ''";
const RECEIPTS: &str = "
    CREATE TABLE IF NOT EXISTS source_event(
        artefact TEXT NOT NULL REFERENCES saves(id) ON DELETE CASCADE,
        origin TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(artefact,origin));
    DROP INDEX IF EXISTS phone_receipt_time;
    CREATE INDEX IF NOT EXISTS phone_receipt_by_origin ON source_event(julianday(recorded_at),artefact)
        WHERE origin IN ('iMessage','Telegram','Phone app');
    DROP TRIGGER IF EXISTS save_source;
    INSERT INTO source_event(artefact,origin,recorded_at)
        SELECT id,'Pip',added FROM saves WHERE NOT EXISTS
        (SELECT 1 FROM source_event WHERE artefact=saves.id);";
const VECTORS: &str = "
    CREATE TABLE IF NOT EXISTS save_vector(
        id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE, model TEXT NOT NULL, vector BLOB NOT NULL);
    CREATE TRIGGER IF NOT EXISTS invalidate_save_vector AFTER UPDATE OF title,note,source,project,ocr,analysis ON saves
        BEGIN DELETE FROM save_vector WHERE id=new.id; END;";
const LEARNING: &str = "
    CREATE INDEX IF NOT EXISTS saves_by_added ON saves(added);
    CREATE TABLE IF NOT EXISTS imessage_receipt(
        sender TEXT NOT NULL, recipient TEXT NOT NULL, handle TEXT NOT NULL,
        save_id TEXT REFERENCES saves(id) ON DELETE SET NULL, sent_at TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(sender,recipient,handle));
    CREATE TRIGGER IF NOT EXISTS forget_imessage_body BEFORE DELETE ON saves BEGIN
        UPDATE imessage_receipt SET body='',sent_at='' WHERE save_id=old.id; END;
    CREATE TABLE IF NOT EXISTS phone_topic(
        save_id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE,
        fingerprint TEXT NOT NULL, engine TEXT NOT NULL, topic TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS phone_topic_lookup ON phone_topic(topic,save_id);
    CREATE TABLE IF NOT EXISTS phone_preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL);";
const WORK: &str = "
    CREATE TABLE IF NOT EXISTS phone_work(
        save_id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE, ready_at INTEGER NOT NULL DEFAULT 0,
        lease TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');";
const TELEGRAM_WORK: &str =
    "INSERT OR IGNORE INTO phone_work(save_id) SELECT save_id FROM telegram_share";
const EVIDENCE: &str = "
    CREATE INDEX IF NOT EXISTS phone_work_ready ON phone_work(done,ready_at);
    CREATE TRIGGER IF NOT EXISTS phone_evidence_changed AFTER UPDATE OF note,analysis,ocr ON saves
        WHEN old.note!=new.note OR old.analysis!=new.analysis OR old.ocr!=new.ocr BEGIN
        DELETE FROM phone_topic WHERE save_id=new.id;
        UPDATE phone_work SET done=0,ready_at=0 WHERE save_id=new.id AND done=1;
        END;";

/// Something a paired phone shared.
#[derive(Clone, Copy, Debug)]
pub enum Capture<'a> {
    /// A link or a note.
    Text(&'a str),
    /// A picture or clip, with the extension of its type such as ".png".
    Media { bytes: &'a [u8], extension: &'a str },
}

/// The save a capture created or joined.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Saved {
    pub id: String,
    pub kind: &'static str,
}

/// The paired phone library in a Desk profile, open for the phone receiver to write.
pub struct PhoneInbox {
    root: PathBuf,
}

impl PhoneInbox {
    /// Opens the library, creating it with the schema the Python transports create.
    pub fn open(root: &Path) -> Result<Self> {
        fs::create_dir_all(root)?;
        let inbox = Self {
            root: root.canonicalize()?,
        };
        inbox.media()?;
        let mut db = inbox.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute_batch(LIBRARY)?;
        if !columns(&tx, "saves")?.contains("analysis") {
            tx.execute_batch(ANALYSIS)?;
        }
        tx.execute_batch(RECEIPTS)?;
        tx.execute_batch(VECTORS)?;
        text_index(&tx)?;
        tx.execute_batch(LEARNING)?;
        let first = !exists(&tx, "phone_work")?;
        tx.execute_batch(WORK)?;
        if first && exists(&tx, "telegram_share")? {
            tx.execute_batch(TELEGRAM_WORK)?;
        }
        tx.execute_batch(EVIDENCE)?;
        tx.commit()?;
        Ok(inbox)
    }

    /// A connection configured as the Python transports configure theirs.
    pub fn connection(&self) -> Result<Connection> {
        let db = Connection::open_with_flags(
            self.root.join("journal.sqlite"),
            OpenFlags::SQLITE_OPEN_READ_WRITE
                | OpenFlags::SQLITE_OPEN_CREATE
                | OpenFlags::SQLITE_OPEN_NOFOLLOW,
        )?;
        db.busy_timeout(Duration::from_secs(12))?;
        db.execute_batch("PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;")?;
        Ok(db)
    }

    fn media(&self) -> Result<PathBuf> {
        directory(&self.root, "saved-media")
    }

    /// Saves a capture. A resend joins the earlier save and adds any new lines of its note.
    pub fn save(&self, capture: Capture<'_>, note: &str, origin: &str) -> Result<Saved> {
        match capture {
            Capture::Text(text) => self.message(text, note, origin),
            Capture::Media { bytes, extension } => self.file(bytes, extension, note, origin),
        }
    }

    fn message(&self, text: &str, note: &str, origin: &str) -> Result<Saved> {
        let text = py_strip(text);
        let length = text.chars().count();
        if length == 0 || length > 65536 {
            return Err(LibraryError::Input(
                "Send a message of 1 to 65,536 characters.",
            ));
        }
        if text
            .char_indices()
            .any(|(i, _)| scheme_at(text, i).is_some())
        {
            // Text that only mentions a web address stays readable as a note.
            if let Ok((url, caption)) = split_link(text) {
                let (id, title) = link_info(&url)?;
                let note: Vec<_> = [caption.as_str(), py_strip(note)]
                    .into_iter()
                    .filter(|part| !part.is_empty())
                    .collect();
                return self.store(&id, "Link", &url, &title, &note.join("\n"), origin);
            }
        }
        let id = format!("{:x}", Sha256::digest(format!("note\0{text}")));
        let title: String = py_lines(text)[0].chars().take(72).collect();
        self.store(&id, "Note", text, &title, note, origin)
    }

    fn store(
        &self,
        id: &str,
        kind: &'static str,
        source: &str,
        title: &str,
        note: &str,
        origin: &str,
    ) -> Result<Saved> {
        let mut db = self.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        save_row(&tx, id, kind, source, title, note, origin)?;
        tx.commit()?;
        Ok(Saved {
            id: id.to_owned(),
            kind,
        })
    }

    fn file(&self, bytes: &[u8], extension: &str, note: &str, origin: &str) -> Result<Saved> {
        let kind = match extension {
            ".png" | ".jpg" => "Image",
            ".mp4" | ".mov" => "Video",
            _ => {
                return Err(LibraryError::Input(
                    "Share a PNG or JPEG picture, or an MP4 or MOV video.",
                ))
            }
        };
        let matches = match extension {
            ".png" => bytes.starts_with(b"\x89PNG\r\n\x1a\n"),
            ".jpg" => bytes.starts_with(b"\xff\xd8\xff"),
            _ => bytes.get(4..8) == Some(b"ftyp"),
        };
        if !matches {
            return Err(LibraryError::Input(
                "The shared file doesn't match its type.",
            ));
        }
        let id = format!("{:x}", Sha256::digest(bytes));
        let media = self.media()?;
        let mut staged = Builder::new()
            .prefix(".phone-")
            .suffix(".part")
            .tempfile_in(&media)?;
        staged.write_all(bytes)?;
        staged.as_file().sync_all()?;

        let mut db = self.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let existing: Option<(String, String)> = tx
            .query_row("SELECT kind,source FROM saves WHERE id=?1", [&id], |r| {
                Ok((r.get(0)?, r.get(1)?))
            })
            .optional()?;
        let name = match existing {
            Some((kind, source)) => media_name(&id, &kind, &source)?,
            None => format!("{id}{extension}"),
        };
        let title = format!("Phone capture{extension}");
        save_row(&tx, &id, kind, &name, &title, note, origin)?;
        let published = publish(staged, &media.join(&name), &id)?;
        match tx.commit() {
            Ok(()) => published.keep(),
            Err(e) => {
                published.undo();
                return Err(e.into());
            }
        }
        Ok(Saved { id, kind })
    }

    /// Phone shares that match a query, best first.
    pub fn search(&self, query: &str, limit: u32) -> Result<Vec<LegacyItem>> {
        search(&self.connection()?, query, limit)
    }

    /// A plain-text summary of a save for the phone, without paths on this laptop.
    pub fn describe(&self, item: &LegacyItem, limit: usize) -> String {
        let cut = |text: &str| text.chars().take(limit).collect::<String>();
        let mut lines = vec![item.title.clone()];
        if !item.added.is_empty() {
            lines.push(format!(
                "Saved {}",
                item.added.chars().take(10).collect::<String>()
            ));
        }
        if !item.note.is_empty() {
            lines.push(format!("Why saved: {}", item.note));
        }
        if !item.project.is_empty() {
            lines.push(format!("Project: {}", item.project));
        }
        if !item.analysis.is_empty() {
            lines.push(format!("Preview: {}", cut(&item.analysis)));
        }
        if !item.ocr.is_empty() {
            let label = match item.kind.as_str() {
                "Presentation" => "Slide text: ",
                "Video" => "Clip transcript: ",
                _ => "Text read from image: ",
            };
            lines.push(format!("{label}{}", cut(&item.ocr)));
        }
        match item.kind.as_str() {
            "Link" => lines.push(item.source.clone()),
            "Note" => lines.push(cut(&item.source)),
            _ => {}
        }
        lines.join("\n")
    }

    /// Phone screenshots whose words haven't been read yet, newest first, with their originals.
    pub fn images_without_text(&self, limit: u32) -> Result<Vec<(String, PathBuf)>> {
        let media = self.media()?;
        let db = self.connection()?;
        let mut stmt = db.prepare(
            "SELECT s.id, s.source FROM saves s JOIN phone_work w ON w.save_id=s.id
             WHERE s.kind='Image' AND s.ocr='' ORDER BY s.added DESC, s.rowid DESC LIMIT ?1",
        )?;
        let rows = stmt.query_map([limit], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
        })?;
        let mut waiting = Vec::new();
        for row in rows {
            let (id, source) = row?;
            if digest_ok(&id) && media_name(&id, "Image", &source).is_ok() {
                waiting.push((id, media.join(source)));
            }
        }
        Ok(waiting)
    }

    /// Records the words read from a screenshot. Text read earlier stays.
    pub fn set_text(&self, id: &str, text: &str) -> Result<bool> {
        if text.trim().is_empty() {
            return Ok(false);
        }
        let db = self.connection()?;
        let changed = db.execute(
            "UPDATE saves SET ocr=?2 WHERE id=?1 AND ocr=''",
            params![id, text],
        )?;
        Ok(changed > 0)
    }

    /// Whether a phone share is due for the Python transports' topic suggestion or reading,
    /// as phone_learning.process_pending selects them.
    pub fn learning_due(&self) -> Result<bool> {
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_secs() as i64);
        let due = self.connection()?.query_row(
            "SELECT EXISTS(SELECT 1 FROM phone_work WHERE done=0 AND ready_at<=?1)",
            [now],
            |r| r.get(0),
        )?;
        Ok(due)
    }
}

fn exists(tx: &Transaction<'_>, name: &str) -> Result<bool> {
    Ok(tx
        .prepare("SELECT 1 FROM sqlite_master WHERE name=?1")?
        .exists([name])?)
}

/// The keyword index that retrieval.setup creates, with the same triggers.
fn text_index(tx: &Transaction<'_>) -> Result<()> {
    if exists(tx, "saves_fts")? {
        return Ok(());
    }
    let fields = SEARCHED.join(",");
    let new = SEARCHED.map(|c| format!("new.{c}")).join(",");
    let old = SEARCHED.map(|c| format!("old.{c}")).join(",");
    let insert = format!("INSERT INTO saves_fts(rowid,{fields}) VALUES(new.rowid,{new});");
    let delete = format!(
        "INSERT INTO saves_fts(saves_fts,rowid,{fields}) VALUES('delete',old.rowid,{old});"
    );
    tx.execute_batch(&format!(
        "CREATE VIRTUAL TABLE saves_fts USING fts5({fields},content='saves',content_rowid='rowid',tokenize='unicode61');
        CREATE TRIGGER saves_fts_insert AFTER INSERT ON saves BEGIN {insert} END;
        CREATE TRIGGER saves_fts_delete AFTER DELETE ON saves BEGIN {delete} END;
        CREATE TRIGGER saves_fts_update AFTER UPDATE OF {fields} ON saves BEGIN {delete}{insert} END;
        INSERT INTO saves_fts(saves_fts) VALUES('rebuild');
        INSERT INTO saves_fts(saves_fts,rank) VALUES('secure-delete',1);"
    ))?;
    Ok(())
}

/// saved_items.SavedItems.save_row for a phone share in the default collection.
fn save_row(
    tx: &Transaction<'_>,
    id: &str,
    kind: &str,
    source: &str,
    title: &str,
    note: &str,
    origin: &str,
) -> Result<()> {
    let recorded_at = chrono::Local::now()
        .format("%Y-%m-%dT%H:%M:%S%:z")
        .to_string();
    let note = py_strip(note);
    let old: Option<(String, String)> = tx
        .query_row("SELECT note,project FROM saves WHERE id=?1", [id], |r| {
            Ok((r.get(0)?, r.get(1)?))
        })
        .optional()?;
    if let Some((old_note, old_project)) = old {
        let notes = py_lines(&old_note);
        let mut merged = notes.clone();
        merged.extend(
            py_lines(note)
                .into_iter()
                .filter(|line| !line.is_empty() && !notes.contains(line)),
        );
        let project = if old_project.is_empty() {
            COLLECTION
        } else {
            old_project.as_str()
        };
        tx.execute(
            "UPDATE saves SET note=?1,project=?2 WHERE id=?3",
            params![merged.join("\n"), project, id],
        )?;
    } else {
        tx.execute(
            "INSERT INTO saves(id,kind,source,title,note,project,ocr,added) VALUES(?1,?2,?3,?4,?5,?6,'',?7)",
            params![id, kind, source, title, note, COLLECTION, recorded_at],
        )?;
        if kind == "Link" {
            tx.execute("INSERT OR IGNORE INTO media_queue(id) VALUES(?1)", [id])?;
        }
    }
    tx.execute(
        "INSERT OR IGNORE INTO source_event(artefact,origin,recorded_at) VALUES(?1,?2,?3)",
        params![id, origin, recorded_at],
    )?;
    if PHONE_ORIGINS.contains(&origin) {
        tx.execute("INSERT OR IGNORE INTO phone_work(save_id) VALUES(?1)", [id])?;
    }
    Ok(())
}

/// The stored name of an existing original, as memory_archive.media_name checks it.
fn media_name(id: &str, kind: &str, source: &str) -> Result<String> {
    let allowed: &[&str] = match kind {
        "Image" => &IMAGES,
        "Video" => &VIDEOS,
        "Presentation" => &[".ppt", ".pptx"],
        _ => {
            return Err(LibraryError::Input(
                "This media ID already belongs to a different kind of save.",
            ))
        }
    };
    match source.strip_prefix(id) {
        Some(extension) if allowed.contains(&extension) => Ok(source.to_owned()),
        _ => Err(error("Invalid original media name in saved library.")),
    }
}

/// How the original was published, so a failed commit can put things back.
enum Published {
    Kept,
    Added(PathBuf),
    Replaced {
        original: PathBuf,
        previous: PathBuf,
    },
}

impl Published {
    fn keep(self) {
        if let Self::Replaced { previous, .. } = self {
            let _ = fs::remove_file(previous);
        }
    }

    fn undo(self) {
        match self {
            Self::Kept => {}
            Self::Added(original) => {
                let _ = fs::remove_file(original);
            }
            Self::Replaced { original, previous } => {
                let _ = fs::rename(previous, original);
            }
        }
    }
}

/// memory_archive.install_original: keep a matching original, otherwise publish the staged bytes.
fn publish(staged: NamedTempFile, original: &Path, id: &str) -> Result<Published> {
    let published = match fs::symlink_metadata(original) {
        Ok(meta) if meta.is_file() => {
            if file_digest(original)? == id {
                return Ok(Published::Kept);
            }
            let previous = staged.path().with_extension("previous");
            fs::copy(original, &previous)?;
            staged.persist(original).map_err(|e| e.error)?;
            Published::Replaced {
                original: original.to_owned(),
                previous,
            }
        }
        Ok(_) => {
            return Err(error(
                "Pip cannot replace a linked file in the phone library.",
            ))
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => {
            staged.persist_noclobber(original).map_err(|e| e.error)?;
            Published::Added(original.to_owned())
        }
        Err(e) => return Err(e.into()),
    };
    #[cfg(unix)]
    if let Some(folder) = original.parent() {
        File::open(folder)?.sync_all()?;
    }
    Ok(published)
}

fn file_digest(path: &Path) -> Result<String> {
    let mut file = File::open(path)?;
    let mut hash = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
    }
    Ok(format!("{:x}", hash.finalize()))
}

/// Python's str.isspace().
fn py_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// Python's str.strip().
fn py_strip(text: &str) -> &str {
    text.trim_matches(py_space)
}

/// Python's str.splitlines().
fn py_lines(text: &str) -> Vec<&str> {
    let mut lines = Vec::new();
    let mut start = 0;
    let mut chars = text.char_indices().peekable();
    while let Some((i, c)) = chars.next() {
        if matches!(
            c,
            '\n' | '\r'
                | '\u{b}'
                | '\u{c}'
                | '\u{1c}'
                | '\u{1d}'
                | '\u{1e}'
                | '\u{85}'
                | '\u{2028}'
                | '\u{2029}'
        ) {
            lines.push(&text[start..i]);
            start = i + c.len_utf8();
            if c == '\r' && chars.peek().is_some_and(|&(_, next)| next == '\n') {
                chars.next();
                start += 1;
            }
        }
    }
    if start < text.len() {
        lines.push(&text[start..]);
    }
    lines
}

/// The length of `https?://` at byte `i`, matched as Python's case-insensitive pattern matches it.
fn scheme_at(text: &str, i: usize) -> Option<usize> {
    let bytes = &text.as_bytes()[i..];
    if bytes.len() < 4 || !bytes[..4].eq_ignore_ascii_case(b"http") {
        return None;
    }
    let after = &text[i + 4..];
    // Python's IGNORECASE also matches the long s (U+017F) for "s".
    let secure = ["s", "S", "\u{17f}"]
        .into_iter()
        .find(|s| after.starts_with(s))
        .map_or(0, str::len);
    after[secure..].starts_with("://").then_some(4 + secure + 3)
}

/// The first web address in shared text and the text around it (saved_items.split_link).
fn split_link(shared: &str) -> Result<(String, String)> {
    let text = py_strip(shared);
    let found = text.char_indices().find_map(|(i, _)| {
        let scheme = scheme_at(text, i)?;
        let length: usize = text[i + scheme..]
            .chars()
            .take_while(|&c| !(py_space(c) || c <= '\u{1f}' || matches!(c, '<' | '>' | '"')))
            .map(char::len_utf8)
            .sum();
        (length > 0).then_some((i, i + scheme + length))
    });
    let (start, end) = found.ok_or(LibraryError::Input(
        "Paste a web link, or use Add files for a screenshot or video.",
    ))?;
    let url = text[start..end].trim_end_matches(['.', ',', ';']);
    let parts = urlsplit(url)?;
    if parts.hostname().is_none() || parts.netloc.contains(['@', '\\']) {
        return Err(invalid_link());
    }
    let remainder = format!("{}{}", &text[..start], &text[end..]);
    Ok((url.to_owned(), py_strip(&remainder).to_owned()))
}

fn invalid_link() -> LibraryError {
    LibraryError::Input("Use a web link starting with https:// or http:// and a host name.")
}

/// The parts of a web address as Python's urllib.parse.urlsplit divides them.
struct Split<'a> {
    scheme: String,
    netloc: &'a str,
    path: &'a str,
    query: &'a str,
    fragment: &'a str,
}

impl Split<'_> {
    fn hostname(&self) -> Option<String> {
        let info = self
            .netloc
            .rsplit_once('@')
            .map_or(self.netloc, |(_, host)| host);
        let host = match info.split_once('[') {
            Some((_, bracketed)) => bracketed
                .split_once(']')
                .map_or(bracketed, |(host, _)| host),
            None => info.split_once(':').map_or(info, |(host, _)| host),
        };
        if host.is_empty() {
            return None;
        }
        // A scoped IPv6 zone keeps its case.
        Some(match host.split_once('%') {
            Some((name, zone)) => format!("{}%{zone}", name.to_lowercase()),
            None => host.to_lowercase(),
        })
    }
}

/// The matched address has no spaces or control characters, so nothing needs removing first.
fn urlsplit(url: &str) -> Result<Split<'_>> {
    let mut rest = url;
    let mut scheme = String::new();
    if let Some(colon) = url.find(':') {
        let name = &url[..colon];
        if name.starts_with(|c: char| c.is_ascii_alphabetic())
            && name
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, '+' | '-' | '.'))
        {
            scheme = name.to_ascii_lowercase();
            rest = &url[colon + 1..];
        }
    }
    let mut netloc = "";
    if let Some(after) = rest.strip_prefix("//") {
        let end = after.find(['/', '?', '#']).unwrap_or(after.len());
        netloc = &after[..end];
        rest = &after[end..];
        match (netloc.contains('['), netloc.contains(']')) {
            (false, false) => {}
            (true, true) => {
                let (_, bracketed) = netloc.split_once('[').unwrap_or_default();
                bracketed_host(
                    bracketed
                        .split_once(']')
                        .map_or(bracketed, |(host, _)| host),
                )?;
            }
            _ => return Err(invalid_link()),
        }
    }
    let (rest, fragment) = rest.split_once('#').unwrap_or((rest, ""));
    let (path, query) = rest.split_once('?').unwrap_or((rest, ""));
    if !netloc.is_ascii() && netloc.contains(NFKC_DELIMITERS) {
        return Err(invalid_link());
    }
    Ok(Split {
        scheme,
        netloc,
        path,
        query,
        fragment,
    })
}

/// Python accepts an IPv6 address, optionally scoped, or an IPvFuture literal in brackets.
fn bracketed_host(host: &str) -> Result<()> {
    if let Some(rest) = host.strip_prefix('v') {
        let valid = rest.split_once('.').is_some_and(|(version, address)| {
            !version.is_empty()
                && version.chars().all(|c| c.is_ascii_hexdigit())
                && !address.is_empty()
        });
        return if valid { Ok(()) } else { Err(invalid_link()) };
    }
    let address = match host.split_once('%') {
        Some((_, zone)) if zone.is_empty() || zone.contains('%') => return Err(invalid_link()),
        Some((address, _)) => address,
        None => host,
    };
    if host.parse::<Ipv4Addr>().is_ok() || address.parse::<Ipv6Addr>().is_err() {
        return Err(invalid_link());
    }
    Ok(())
}

/// saved_items.SavedItems.link_info: the ID of a link's canonical address, and its title.
fn link_info(url: &str) -> Result<(String, String)> {
    let parts = urlsplit(url)?;
    let host = parts.hostname().ok_or_else(invalid_link)?;
    let title = if parts.path == "/" {
        host.clone()
    } else {
        format!("{host}{}", parts.path.trim_end_matches('/'))
    };
    let canonical = match instagram_post(&host, parts.path) {
        // Instagram exports sometimes use /p/ even when the shared URL uses /reel/.
        Some(post) => format!("https://www.instagram.com/p/{post}"),
        None => {
            let mut url = String::new();
            if !parts.scheme.is_empty() {
                url.push_str(&parts.scheme);
                url.push(':');
            }
            url.push_str("//");
            url.push_str(&parts.netloc.to_lowercase());
            url.push_str(parts.path);
            if !parts.query.is_empty() {
                url.push('?');
                url.push_str(parts.query);
            }
            if !parts.fragment.is_empty() {
                url.push('#');
                url.push_str(parts.fragment);
            }
            url
        }
    };
    Ok((format!("{:x}", Sha256::digest(canonical)), title))
}

fn instagram_post<'a>(host: &str, path: &'a str) -> Option<&'a str> {
    if !matches!(
        host,
        "instagram.com" | "www.instagram.com" | "m.instagram.com"
    ) {
        return None;
    }
    let rest = ["/p/", "/reel/", "/reels/", "/tv/"]
        .into_iter()
        .find_map(|prefix| path.strip_prefix(prefix))?;
    let post = rest.strip_suffix('/').unwrap_or(rest);
    let valid = !post.is_empty()
        && post
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-');
    valid.then_some(post)
}
