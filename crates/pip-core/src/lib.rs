pub mod capture;
pub mod companion;
pub mod migration;
pub mod sessions;
pub mod work;

use std::fmt;
use std::fs::{self, File};
use std::io::{self, Cursor, ErrorKind, Read, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;

use image::{ImageFormat, ImageReader, Limits};
use rusqlite::{params, Connection, OpenFlags, OptionalExtension, Row, TransactionBehavior};
use serde::Serialize;
use sha2::{Digest, Sha256};
use tempfile::NamedTempFile;

const ORIGIN: &str = "Desktop file picker";
const WINDOW_ORIGIN: &str = "Window capture";
const PNG_END: &[u8] = b"\0\0\0\0IEND\xae\x42\x60\x82";
const DATABASE: &str = "screenshot-library.sqlite3";
const MAX_BYTES: u64 = 64 * 1024 * 1024;
const MAX_DECODED_BYTES: u64 = 192 * 1024 * 1024;
const MAX_SIDE: u32 = 32768;
const COLUMNS: &str = "capture_id, id, filename, project, reason, origin, created_at";
// Words read from each saved original. Additive: dropping the table restores the earlier library.
const TEXT_SCHEMA: &str = "CREATE TABLE IF NOT EXISTS original_text(
    id TEXT PRIMARY KEY REFERENCES originals(id) ON DELETE CASCADE,
    search_text TEXT NOT NULL)";
// A capture's own fields plus any words read from its original.
const SEARCHABLE: &str = "(captures.search_text || char(10) || coalesce((SELECT t.search_text FROM original_text t WHERE t.id = captures.id), ''))";
// Matches the filler words the phone receiver ignores in saved_items.py.
const FILLER: &str = "a an and are as at be by about did do does for from find how i in is it me my of on or pip please remember saved saves save show something that the this to was what what's where which with you your reel reels screenshot screenshots link links file files clip";

/// Every remaining word must appear in `column`, in any order. Each word stays literal text.
/// Filler words are dropped only when another word remains.
pub(crate) fn search_words(query: &str, column: &str) -> (String, Vec<String>) {
    let words: Vec<String> = query
        .split_whitespace()
        .map(|word| {
            word.trim_matches(|c| {
                matches!(
                    c,
                    '.' | ',' | ';' | ':' | '!' | '?' | '"' | '\'' | '(' | ')'
                )
            })
            .to_lowercase()
        })
        .filter(|word| !word.is_empty())
        .take(32)
        .collect();
    let kept: Vec<String> = words
        .iter()
        .filter(|word| !FILLER.split(' ').any(|filler| filler == word.as_str()))
        .cloned()
        .collect();
    let words = if kept.is_empty() { words } else { kept };
    let filter = (1..=words.len())
        .map(|n| format!(" AND instr({column}, ?{n}) > 0"))
        .collect();
    (filter, words)
}

#[derive(Debug)]
pub enum LibraryError {
    Input(&'static str),
    Migration(String),
    Storage(io::Error),
    Database(rusqlite::Error),
}

impl fmt::Display for LibraryError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Input(message) => f.write_str(message),
            Self::Migration(message) => f.write_str(message),
            Self::Storage(e) => write!(f, "Pip couldn't access the screenshot or its local library ({e})."),
            Self::Database(_) => f.write_str("Pip couldn't read or write its local library. Check free space and access, then try again."),
        }
    }
}

impl std::error::Error for LibraryError {}

impl From<io::Error> for LibraryError {
    fn from(value: io::Error) -> Self {
        Self::Storage(value)
    }
}

impl From<rusqlite::Error> for LibraryError {
    fn from(value: rusqlite::Error) -> Self {
        Self::Database(value)
    }
}

type Result<T> = std::result::Result<T, LibraryError>;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Screenshot {
    pub capture_id: i64,
    pub id: String,
    pub filename: String,
    pub project: String,
    pub reason: String,
    pub origin: String,
    pub created_at: i64,
}

fn read_capture(row: &Row<'_>) -> rusqlite::Result<Screenshot> {
    Ok(Screenshot {
        capture_id: row.get(0)?,
        id: row.get(1)?,
        filename: row.get(2)?,
        project: row.get(3)?,
        reason: row.get(4)?,
        origin: row.get(5)?,
        created_at: row.get(6)?,
    })
}

/// The supplied directory is the new local profile, separate from either legacy database.
pub struct Library {
    root: PathBuf,
}

impl Library {
    pub fn open(profile: &Path) -> Result<Self> {
        let mut directories = fs::DirBuilder::new();
        directories.recursive(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            directories.mode(0o700);
        }
        directories.create(profile)?;
        let library = Self {
            root: profile.canonicalize()?,
        };
        let mut db = library.connect(true)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let version = tx.query_row("PRAGMA user_version", [], |r| r.get::<_, u32>(0))?;
        match version {
            0 => {
                let tables: i64 = tx.query_row(
                    "SELECT count(*) FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'",
                    [],
                    |row| row.get(0),
                )?;
                if tables != 0 {
                    return Err(LibraryError::Input(
                        "This directory already contains an unrecognized screenshot library.",
                    ));
                }
                tx.execute_batch(include_str!("schema.sql"))?;
            }
            1 | 2 => {}
            _ => {
                return Err(LibraryError::Input(
                    "This library needs a newer version of Pip.",
                ))
            }
        }
        if version < 2 {
            tx.execute_batch(work::SCHEMA)?;
            tx.execute_batch(include_str!("migration.sql"))?;
            tx.pragma_update(None, "user_version", 2)?;
        }
        tx.execute_batch(companion::SCHEMA)?;
        tx.execute_batch(TEXT_SCHEMA)?;
        migration::cleanup(&library.root, &tx)?;
        tx.commit()?;
        Ok(library)
    }

    fn connect(&self, create: bool) -> Result<Connection> {
        let mut flags = OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_NOFOLLOW;
        if create {
            flags |= OpenFlags::SQLITE_OPEN_CREATE;
        }
        let db = Connection::open_with_flags(self.root.join(DATABASE), flags)?;
        db.busy_timeout(Duration::from_secs(10))?;
        db.pragma_update(None, "foreign_keys", true)?;
        Ok(db)
    }

    pub fn save_screenshot(&self, path: &Path, project: &str, reason: &str) -> Result<Screenshot> {
        let filename = path
            .file_name()
            .ok_or(LibraryError::Input("Pick a screenshot file."))?
            .to_string_lossy();
        let (bytes, extension) = read_image(path)?;
        self.store(&bytes, extension, &filename, ORIGIN, project, reason)
    }

    /// Saves a window the user chose on screen, as encoded by `capture::png`.
    pub fn save_window(&self, png: &[u8], title: &str) -> Result<Screenshot> {
        if !png.starts_with(b"\x89PNG\r\n\x1a\n") || !png.ends_with(PNG_END) {
            return Err(LibraryError::Input("Pip couldn't save this window."));
        }
        let filename = capture::window_file_name(title);
        self.store(png, "png", &filename, WINDOW_ORIGIN, "", "")
    }

    /// Saves a picture pasted or dropped into the Desk. Its name keeps only the last path part.
    pub fn save_image(&self, bytes: &[u8], name: &str, origin: &str) -> Result<Screenshot> {
        if bytes.len() as u64 > MAX_BYTES {
            return Err(LibraryError::Input(
                "Choose a screenshot of 64 MiB or less.",
            ));
        }
        let extension = image_extension(bytes)?;
        let filename = capture::picture_file_name(name, extension);
        self.store(bytes, extension, &filename, origin, "", "")
    }

    /// Replaces a save's project and note. If an earlier save of the same picture already
    /// has them, the two become one.
    pub fn annotate(&self, capture_id: i64, project: &str, reason: &str) -> Result<Screenshot> {
        let (project, reason) = (project.trim(), reason.trim());
        if project.chars().count() > 200 || reason.chars().count() > 2000 {
            return Err(LibraryError::Input(
                "Keep the project under 200 characters and the note under 2,000.",
            ));
        }
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let (id, filename, origin): (String, String, String) = tx
            .query_row(
                "SELECT id, filename, origin FROM captures WHERE capture_id=?1",
                [capture_id],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
            )
            .optional()?
            .ok_or(LibraryError::Input("Pip couldn't find that save."))?;
        let earlier: Option<i64> = tx
            .query_row(
                "SELECT capture_id FROM captures WHERE id=?1 AND filename=?2 AND project=?3
                 AND reason=?4 AND origin=?5 AND capture_id<>?6",
                params![id, filename, project, reason, origin, capture_id],
                |row| row.get(0),
            )
            .optional()?;
        let kept = match earlier {
            Some(earlier) => {
                tx.execute("DELETE FROM captures WHERE capture_id=?1", [capture_id])?;
                earlier
            }
            None => {
                let search_text = format!("{filename}\n{project}\n{reason}").to_lowercase();
                tx.execute(
                    "UPDATE captures SET project=?2, reason=?3, search_text=?4 WHERE capture_id=?1",
                    params![capture_id, project, reason, search_text],
                )?;
                capture_id
            }
        };
        let capture = tx.query_row(
            &format!("SELECT {COLUMNS} FROM captures WHERE capture_id=?1"),
            [kept],
            read_capture,
        )?;
        tx.commit()?;
        Ok(capture)
    }

    fn store(
        &self,
        bytes: &[u8],
        extension: &str,
        filename: &str,
        origin: &str,
        project: &str,
        reason: &str,
    ) -> Result<Screenshot> {
        // Both are optional. An empty value records that the user didn't supply one.
        let project = project.trim();
        let reason = reason.trim();
        let id = format!("{:x}", Sha256::digest(bytes));
        let search_text = format!("{filename}\n{project}\n{reason}").to_lowercase();

        // SQLite commits the original and its capture together. A retry reuses both.
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute(
            "INSERT INTO originals(id, format, bytes) VALUES (?1, ?2, ?3) ON CONFLICT(id) DO NOTHING",
            params![id, extension, bytes],
        )?;
        tx.execute(
            "INSERT INTO captures(id, filename, project, reason, origin, created_at, search_text)
             VALUES (?1, ?2, ?3, ?4, ?5, unixepoch(), ?6)
             ON CONFLICT(id, filename, project, reason, origin) DO NOTHING",
            params![id, filename, project, reason, origin, search_text],
        )?;
        let capture = tx.query_row(
            &format!("SELECT {COLUMNS} FROM captures WHERE id=?1 AND filename=?2 AND project=?3 AND reason=?4 AND origin=?5"),
            params![id, filename, project, reason, origin],
            read_capture,
        )?;
        tx.commit()?;
        Ok(capture)
    }

    /// Empty search lists recent saves. Treat all user input as literal text.
    pub fn search(&self, query: &str) -> Result<Vec<Screenshot>> {
        let db = self.connect(false)?;
        let (filter, words) = search_words(query, SEARCHABLE);
        let mut stmt = db.prepare(&format!(
            "SELECT {COLUMNS} FROM captures WHERE 1{filter}
             ORDER BY created_at DESC, capture_id DESC LIMIT 100"
        ))?;
        let rows = stmt.query_map(rusqlite::params_from_iter(&words), read_capture)?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Saved originals whose words haven't been read yet, most recently saved first.
    pub fn originals_without_text(&self, limit: u32) -> Result<Vec<String>> {
        let db = self.connect(false)?;
        let mut stmt = db.prepare(
            "SELECT id FROM captures c WHERE NOT EXISTS (SELECT 1 FROM original_text t WHERE t.id = c.id)
             GROUP BY id ORDER BY max(created_at) DESC LIMIT ?1",
        )?;
        let rows = stmt.query_map([limit], |row| row.get(0))?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Records the words read from a saved original. Every save of that original can then be found by them.
    pub fn set_text(&self, id: &str, text: &str) -> Result<()> {
        self.connect(false)?.execute(
            "INSERT INTO original_text(id, search_text) VALUES (?1, ?2)
             ON CONFLICT(id) DO UPDATE SET search_text = excluded.search_text",
            params![id, text.to_lowercase()],
        )?;
        Ok(())
    }

    /// The bytes of a saved original, after checking them against its content ID.
    pub fn original_bytes(&self, id: &str) -> Result<Vec<u8>> {
        Ok(self.verified(id)?.1)
    }

    fn verified(&self, id: &str) -> Result<(String, Vec<u8>)> {
        let missing = || LibraryError::Input("Pip couldn't find that saved screenshot.");
        if id.len() != 64
            || !id
                .bytes()
                .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
        {
            return Err(missing());
        }
        let db = self.connect(false)?;
        let (format, bytes): (String, Vec<u8>) = db
            .query_row(
                "SELECT format, bytes FROM originals WHERE id=?1 AND length(bytes) BETWEEN 1 AND ?2",
                params![id, MAX_BYTES as i64],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .optional()?
            .ok_or_else(missing)?;
        if !matches!(format.as_str(), "png" | "jpg")
            || format!("{:x}", Sha256::digest(&bytes)) != id
        {
            return Err(LibraryError::Input(
                "The stored original failed its integrity check.",
            ));
        }
        Ok((format, bytes))
    }

    /// Only a saved content ID can select a file for the operating system's viewer.
    pub fn original(&self, id: &str) -> Result<PathBuf> {
        let (format, bytes) = self.verified(id)?;

        let directory = self.root.join("originals");
        fs::create_dir_all(&directory)?;
        if directory.canonicalize()? != directory
            || fs::symlink_metadata(&directory)?.file_type().is_symlink()
        {
            return Err(LibraryError::Input(
                "The original must open from Pip's own media directory.",
            ));
        }
        let path = directory.join(format!("{id}.{format}"));
        match fs::symlink_metadata(&path) {
            Ok(meta) => {
                if !meta.is_file() || path.canonicalize()? != path {
                    return Err(LibraryError::Input(
                        "Pip found an unexpected link at the saved original.",
                    ));
                }
                if meta.len() == bytes.len() as u64 {
                    let mut existing = Vec::with_capacity(bytes.len());
                    File::open(&path)?
                        .take(MAX_BYTES + 1)
                        .read_to_end(&mut existing)?;
                    if existing == bytes {
                        return Ok(path);
                    }
                }
            }
            Err(e) if e.kind() == ErrorKind::NotFound => {}
            Err(e) => return Err(e.into()),
        }
        // A viewer may edit its copy. Restore from the transactionally saved bytes.
        let mut file = NamedTempFile::new_in(directory)?;
        file.write_all(&bytes)?;
        file.as_file().sync_all()?;
        file.persist(&path).map_err(|e| e.error)?;
        Ok(path)
    }
}

fn read_image(path: &Path) -> Result<(Vec<u8>, &'static str)> {
    let invalid = || LibraryError::Input("Choose a complete PNG or JPEG screenshot.");
    if !fs::metadata(path)?.is_file() {
        return Err(invalid());
    }
    let file = File::open(path)?;
    let before = file.metadata()?;
    if !before.is_file() {
        return Err(invalid());
    }
    if before.len() > MAX_BYTES {
        return Err(LibraryError::Input(
            "Choose a screenshot of 64 MiB or less.",
        ));
    }
    let mut bytes = Vec::with_capacity(before.len() as usize);
    (&file).take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
    let after = file.metadata()?;
    if bytes.len() as u64 != before.len()
        || before.len() != after.len()
        || before.modified()? != after.modified()?
    {
        return Err(LibraryError::Input(
            "The screenshot changed while Pip was saving it. Pick it again.",
        ));
    }
    let extension = image_extension(&bytes)?;
    Ok((bytes, extension))
}

/// The file extension of a complete PNG or JPEG that decodes within Pip's limits.
fn image_extension(bytes: &[u8]) -> Result<&'static str> {
    let invalid = || LibraryError::Input("Choose a complete PNG or JPEG screenshot.");
    let format = image::guess_format(bytes).map_err(|_| invalid())?;
    // Decoders can finish the pixel data before the file's terminator arrives.
    let extension = match format {
        ImageFormat::Png if bytes.ends_with(PNG_END) => "png",
        ImageFormat::Jpeg if bytes.ends_with(&[0xff, 0xd9]) => "jpg",
        _ => return Err(invalid()),
    };
    let mut limits = Limits::default();
    limits.max_image_width = Some(MAX_SIDE);
    limits.max_image_height = Some(MAX_SIDE);
    limits.max_alloc = Some(MAX_DECODED_BYTES);
    let mut reader = ImageReader::with_format(Cursor::new(bytes), format);
    reader.limits(limits);
    reader.decode().map_err(|err| match err {
        image::ImageError::Limits(_) => {
            LibraryError::Input("Choose a smaller screenshot. Its decoded image is too large.")
        }
        _ => invalid(),
    })?;
    Ok(extension)
}
