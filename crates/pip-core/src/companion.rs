use super::{Library, LibraryError, Result};
use rusqlite::{params, TransactionBehavior};
use serde::Serialize;
use std::{
    fs,
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};

pub const SCHEMA: &str = "
CREATE TABLE IF NOT EXISTS day_item(id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, due INTEGER, done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS habit_check(item TEXT NOT NULL REFERENCES day_item ON DELETE CASCADE, day TEXT NOT NULL, PRIMARY KEY(item,day));
CREATE TABLE IF NOT EXISTS search_folder(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS personal_file(id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL REFERENCES search_folder ON DELETE CASCADE,
    name TEXT NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL, modified INTEGER NOT NULL, photo INTEGER NOT NULL, caption TEXT NOT NULL DEFAULT '', UNIQUE(folder,path));
CREATE VIRTUAL TABLE IF NOT EXISTS personal_text USING fts5(name,caption,content='personal_file',content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS personal_insert AFTER INSERT ON personal_file BEGIN INSERT INTO personal_text(rowid,name,caption) VALUES(new.id,new.name,new.caption); END;
CREATE TRIGGER IF NOT EXISTS personal_remove AFTER DELETE ON personal_file BEGIN INSERT INTO personal_text(personal_text,rowid,name,caption) VALUES('delete',old.id,old.name,old.caption); END;
CREATE TRIGGER IF NOT EXISTS personal_update AFTER UPDATE OF name,caption ON personal_file BEGIN
INSERT INTO personal_text(personal_text,rowid,name,caption) VALUES('delete',old.id,old.name,old.caption);
INSERT INTO personal_text(rowid,name,caption) VALUES(new.id,new.name,new.caption); END;";

#[derive(Serialize)]
pub struct DayItem {
    pub id: String,
    pub kind: String,
    pub title: String,
    pub due: Option<i64>,
    pub done: bool,
}
#[derive(Serialize)]
pub struct Folder {
    pub id: i64,
    pub path: String,
}
#[derive(Serialize)]
pub struct FoundFile {
    pub id: i64,
    pub name: String,
    pub path: String,
    pub caption: String,
}
#[derive(Clone)]
pub struct Photo {
    pub id: i64,
    pub path: PathBuf,
    pub size: i64,
    pub modified: i64,
}

fn day_key(day: &str) -> Result<()> {
    let bytes = day.as_bytes();
    if bytes.len() != 10
        || !bytes.iter().enumerate().all(|(i, c)| {
            if i == 4 || i == 7 {
                *c == b'-'
            } else {
                c.is_ascii_digit()
            }
        })
    {
        return Err(LibraryError::Input("Choose a calendar day."));
    }
    Ok(())
}

impl Library {
    pub fn day_items(&self, day: &str) -> Result<Vec<DayItem>> {
        day_key(day)?;
        let db = self.connect(false)?;
        let mut stmt=db.prepare("SELECT id,kind,title,due,CASE kind WHEN 'habit' THEN EXISTS(SELECT 1 FROM habit_check WHERE item=id AND day=?1) ELSE done END FROM day_item ORDER BY done, due IS NULL,due,rowid DESC")?;
        let rows = stmt.query_map([day], |r| {
            Ok(DayItem {
                id: r.get(0)?,
                kind: r.get(1)?,
                title: r.get(2)?,
                due: r.get(3)?,
                done: r.get(4)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }
    pub fn add_day_item(&self, id: &str, kind: &str, title: &str, due: Option<i64>) -> Result<()> {
        let title = title.trim();
        if !matches!(kind, "note" | "task" | "reminder" | "habit")
            || id.is_empty()
            || id.len() > 80
            || title.is_empty()
            || title.chars().count() > 3000
            || (kind == "reminder") != due.is_some()
            || due.is_some_and(|d| !(1..=253402300799).contains(&d))
        {
            return Err(LibraryError::Input(
                "Enter a title and a valid reminder time.",
            ));
        }
        let db = self.connect(false)?;
        let count=db.execute("INSERT INTO day_item(id,kind,title,due) VALUES(?1,?2,?3,?4) ON CONFLICT(id) DO UPDATE SET id=excluded.id WHERE kind=excluded.kind AND title=excluded.title AND due IS excluded.due",params![id,kind,title,due])?;
        if count == 0 {
            return Err(LibraryError::Input(
                "This item was already saved with different details.",
            ));
        }
        Ok(())
    }
    pub fn check_day_item(&self, id: &str, day: &str, done: bool) -> Result<()> {
        day_key(day)?;
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let kind: String =
            tx.query_row("SELECT kind FROM day_item WHERE id=?", [id], |r| r.get(0))?;
        if kind == "habit" {
            if done {
                tx.execute("INSERT OR IGNORE INTO habit_check VALUES(?,?)", (id, day))?;
            } else {
                tx.execute("DELETE FROM habit_check WHERE item=? AND day=?", (id, day))?;
            }
        } else {
            tx.execute("UPDATE day_item SET done=? WHERE id=?", (done, id))?;
        }
        tx.commit()?;
        Ok(())
    }
    pub fn remove_day_item(&self, id: &str) -> Result<()> {
        self.connect(false)?
            .execute("DELETE FROM day_item WHERE id=?", [id])?;
        Ok(())
    }
    pub fn search_folders(&self) -> Result<Vec<Folder>> {
        let db = self.connect(false)?;
        let mut stmt = db.prepare("SELECT id,path FROM search_folder ORDER BY path")?;
        let rows = stmt.query_map([], |r| {
            Ok(Folder {
                id: r.get(0)?,
                path: r.get(1)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }
    pub fn add_search_folder(&self, path: &Path) -> Result<Folder> {
        let root = path.canonicalize()?;
        if !root.is_dir() || root.parent().is_none() || root.starts_with(&self.root) {
            return Err(LibraryError::Input("Choose a personal folder."));
        }
        let path = root
            .to_str()
            .ok_or(LibraryError::Input("This folder name is unsupported."))?
            .to_owned();
        let id=self.connect(false)?.query_row("INSERT INTO search_folder(path) VALUES(?) ON CONFLICT(path) DO UPDATE SET path=excluded.path RETURNING id",[&path],|r|r.get(0))?;
        self.refresh_search_folder(id)?;
        Ok(Folder { id, path })
    }
    pub fn forget_search_folder(&self, id: i64) -> Result<()> {
        self.connect(false)?
            .execute("DELETE FROM search_folder WHERE id=?", [id])?;
        Ok(())
    }
    pub fn refresh_search_folder(&self, id: i64) -> Result<()> {
        // Build the new listing outside the writer transaction. Serialize competing scans
        // in the Desk and publish only a complete traversal.
        let mut db = self.connect(false)?;
        let root: PathBuf = db
            .query_row("SELECT path FROM search_folder WHERE id=?", [id], |r| {
                r.get::<_, String>(0)
            })?
            .into();
        if root.canonicalize()? != root {
            return Err(LibraryError::Input(
                "Choose this folder again after it was moved.",
            ));
        }
        db.execute_batch("CREATE TEMP TABLE scanned(path TEXT PRIMARY KEY,name TEXT,size INTEGER,modified INTEGER,photo INTEGER)")?;
        let mut dirs = vec![root.clone()];
        {
            let tx = db.transaction()?;
            let mut put = tx.prepare("INSERT INTO scanned VALUES(?,?,?,?,?)")?;
            while let Some(dir) = dirs.pop() {
                if dir.canonicalize()? != dir {
                    return Err(LibraryError::Input(
                        "A folder moved during indexing. Refresh and try again.",
                    ));
                }
                for ent in fs::read_dir(&dir)? {
                    let ent = ent?;
                    let path = ent.path();
                    let Some(name) = path.file_name().and_then(|s| s.to_str()) else {
                        continue;
                    };
                    if name.starts_with('.') || path == self.root {
                        continue;
                    }
                    let meta = fs::symlink_metadata(&path)?;
                    if meta.is_symlink() {
                        continue;
                    }
                    #[cfg(windows)]
                    {
                        use std::os::windows::fs::MetadataExt;
                        if meta.file_attributes() & 0x400 != 0 {
                            continue;
                        }
                    }
                    if meta.is_dir() {
                        if name != "node_modules" {
                            dirs.push(path);
                        }
                        continue;
                    }
                    if !meta.is_file() {
                        continue;
                    }
                    let Some(relative) = path.strip_prefix(&root).ok().and_then(|p| p.to_str())
                    else {
                        continue;
                    };
                    let photo = path.extension().and_then(|s| s.to_str()).is_some_and(|s| {
                        matches!(s.to_ascii_lowercase().as_str(), "png" | "jpg" | "jpeg")
                    });
                    put.execute(params![
                        relative,
                        name,
                        i64::try_from(meta.len()).unwrap_or(i64::MAX),
                        modified(&meta),
                        photo
                    ])?;
                }
            }
            drop(put);
            tx.commit()?;
        }
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if !tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM search_folder WHERE id=?)",
            [id],
            |r| r.get::<_, bool>(0),
        )? {
            return Err(LibraryError::Input("This folder was removed."));
        }
        tx.execute(
            "DELETE FROM personal_file WHERE folder=? AND path NOT IN (SELECT path FROM scanned)",
            [id],
        )?;
        tx.execute("INSERT INTO personal_file(folder,path,name,size,modified,photo) SELECT ?1,path,name,size,modified,photo FROM scanned WHERE true
        ON CONFLICT(folder,path) DO UPDATE SET size=excluded.size,modified=excluded.modified,caption='' WHERE personal_file.size!=excluded.size OR personal_file.modified!=excluded.modified",[id])?;
        tx.commit()?;
        Ok(())
    }
    pub fn find_files(&self, query: &str, photos: bool) -> Result<Vec<FoundFile>> {
        if query.len() > 600 {
            return Err(LibraryError::Input("Use a shorter search."));
        }
        let db = self.connect(false)?;
        let query = query.trim();
        let mut sql =
            "SELECT f.id,f.name,f.path,f.caption FROM personal_file f WHERE (?1=0 OR photo=1)"
                .to_owned();
        let mut args = vec![rusqlite::types::Value::Integer(photos as i64)];
        for word in query.split_whitespace().take(10) {
            if word.chars().count() >= 3 {
                sql.push_str(
                    " AND f.id IN (SELECT rowid FROM personal_text WHERE personal_text MATCH ?)",
                );
                args.push(format!("\"{}\"", word.replace('"', "\"\"")).into());
            } else {
                sql.push_str(" AND instr(lower(f.name||' '||f.caption),lower(?))>0");
                args.push(word.to_owned().into());
            }
        }
        sql.push_str(" ORDER BY f.modified DESC,f.id DESC LIMIT 100");
        let mut stmt = db.prepare(&sql)?;
        let rows = stmt.query_map(rusqlite::params_from_iter(args), |r| {
            Ok(FoundFile {
                id: r.get(0)?,
                name: r.get(1)?,
                path: r.get(2)?,
                caption: r.get(3)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }
    pub fn locate_file(&self, id: i64) -> Result<PathBuf> {
        let (root,relative):(String,String)=self.connect(false)?.query_row("SELECT d.path,f.path FROM personal_file f JOIN search_folder d ON d.id=f.folder WHERE f.id=?",[id],|r|Ok((r.get(0)?,r.get(1)?)))?;
        let root = Path::new(&root);
        let expected = root.join(relative);
        let found = expected.canonicalize()?;
        if found != expected || !found.starts_with(root) || !found.is_file() {
            return Err(LibraryError::Input(
                "The original moved. Refresh this folder.",
            ));
        }
        Ok(found)
    }
    pub fn photos_to_read(&self, folder: i64, after: i64) -> Result<Vec<Photo>> {
        let db = self.connect(false)?;
        let mut stmt=db.prepare("SELECT id,size,modified FROM personal_file WHERE folder=? AND id>? AND photo AND caption='' ORDER BY id LIMIT 1")?;
        let rows = stmt.query_map((folder, after), |r| {
            Ok((r.get::<_, i64>(0)?, r.get(1)?, r.get(2)?))
        })?;
        let mut out = Vec::new();
        for row in rows {
            let (id, size, modified) = row?;
            out.push(Photo {
                id,
                path: self.locate_file(id)?,
                size,
                modified,
            });
        }
        Ok(out)
    }
    pub fn save_caption(&self, photo: &Photo, caption: &str) -> Result<()> {
        let meta = fs::metadata(self.locate_file(photo.id)?)?;
        if meta.len() as i64 != photo.size || modified(&meta) != photo.modified {
            return Err(LibraryError::Input(
                "The photo changed. Refresh the folder.",
            ));
        }
        if self.connect(false)?.execute(
            "UPDATE personal_file SET caption=? WHERE id=? AND size=? AND modified=?",
            params![caption, photo.id, photo.size, photo.modified],
        )? != 1
        {
            return Err(LibraryError::Input("The folder changed during indexing."));
        }
        Ok(())
    }
}
fn modified(meta: &fs::Metadata) -> i64 {
    meta.modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|t| i64::try_from(t.as_nanos()).unwrap_or(i64::MAX))
        .unwrap_or(0)
}

impl Photo {
    pub fn preview(&self) -> Result<Vec<u8>> {
        use image::{ImageFormat, ImageReader, Limits};
        use std::io::{Cursor, Read};
        let bad = || LibraryError::Input("Could not read this JPEG or PNG photo.");
        if self.size <= 0 || self.size as u64 > super::MAX_BYTES {
            return Err(bad());
        }
        let mut bytes = Vec::new();
        fs::File::open(&self.path)?
            .take(super::MAX_BYTES + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() as i64 != self.size {
            return Err(bad());
        }
        let mut decoder = ImageReader::new(Cursor::new(bytes)).with_guessed_format()?;
        let mut limits = Limits::default();
        limits.max_image_width = Some(super::MAX_SIDE);
        limits.max_image_height = Some(super::MAX_SIDE);
        limits.max_alloc = Some(super::MAX_DECODED_BYTES);
        decoder.limits(limits);
        let image = decoder
            .decode()
            .map_err(|_| bad())?
            .thumbnail(512, 512)
            .to_rgb8();
        let mut out = Cursor::new(Vec::new());
        image
            .write_to(&mut out, ImageFormat::Jpeg)
            .map_err(|_| bad())?;
        Ok(out.into_inner())
    }
}
