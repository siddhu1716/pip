//! Live read-only view of the paired phone library inside this Desk profile.
use super::*;

pub enum PhoneTarget {
    Link(String),
    File(PathBuf),
}

const FIELDS: &str = "s.id,s.kind,s.source,s.title,s.note,s.project,substr(s.ocr,1,2000),
    s.added,s.visited,substr(s.analysis,1,2000)";

impl Library {
    fn phone_db(&self) -> Result<Option<(PathBuf, Connection)>> {
        let root = self.root.join("phone-inbox");
        if !root.join("journal.sqlite").try_exists()? {
            return Ok(None);
        }
        let root = safe_child(&self.root, "phone-inbox")?;
        let db = read_only(&safe_child(&root, "journal.sqlite")?)?;
        if !db
            .prepare("SELECT 1 FROM sqlite_schema WHERE name='phone_work' AND type='table'")?
            .exists([])?
        {
            return Ok(None);
        }
        Ok(Some((root, db)))
    }

    pub fn search_phone_items(&self, query: &str) -> Result<Vec<LegacyItem>> {
        let Some((_, db)) = self.phone_db()? else {
            return Ok(vec![]);
        };
        let terms: Vec<_> = query
            .split(|c: char| !c.is_alphanumeric())
            .filter(|s| !s.is_empty())
            .take(32)
            .map(|s| format!("\"{}\"", s.chars().take(100).collect::<String>()))
            .collect();
        if !query.trim().is_empty() && terms.is_empty() {
            return Ok(vec![]);
        }
        let mut sql = format!("SELECT {FIELDS},t.topic,
            (SELECT recorded_at FROM source_event WHERE artefact=s.id AND origin='Telegram'),
            (SELECT recorded_at FROM source_event WHERE artefact=s.id AND origin='iMessage')
            FROM saves s JOIN phone_work w ON w.save_id=s.id LEFT JOIN phone_topic t ON t.save_id=s.id");
        let mut bindings = vec![];
        if !terms.is_empty() {
            sql.push_str(" WHERE s.rowid IN (SELECT rowid FROM saves_fts WHERE saves_fts MATCH ?1
                UNION SELECT s2.rowid FROM phone_topic t2 JOIN saves s2 ON t2.save_id=s2.id WHERE t2.topic=?2)");
            bindings.extend([terms.join(" OR "), query.trim().to_lowercase()]);
        }
        sql.push_str(" ORDER BY s.added DESC,s.rowid DESC LIMIT 100");
        let mut stmt = db.prepare(&sql)?;
        let rows = stmt.query_map(rusqlite::params_from_iter(bindings), |r| {
            let mut row = item(r)?;
            row.topic = r.get(10)?;
            for (index, origin) in [(11, "Telegram"), (12, "iMessage")] {
                if let Some(recorded_at) = r.get::<_, Option<String>>(index)? {
                    row.origins.push(SourceEvent {
                        origin: origin.into(),
                        recorded_at,
                    });
                }
            }
            if !matches!(row.kind.as_str(), "Link" | "Note") {
                row.source.clear();
            }
            Ok(row)
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn phone_target(&self, id: &str) -> Result<PhoneTarget> {
        let missing = || error("This phone share is unavailable.");
        if !digest_ok(id) {
            return Err(missing());
        }
        let (root, db) = self.phone_db()?.ok_or_else(missing)?;
        let data = db
            .query_row(
                &format!(
                    "SELECT {FIELDS} FROM saves s JOIN phone_work w ON s.id=w.save_id
            WHERE s.id=?1"
                ),
                [id],
                item,
            )
            .optional()?
            .ok_or_else(missing)?;
        if data.kind == "Link" {
            checked_link(&data.source)?;
            return Ok(PhoneTarget::Link(data.source));
        }
        let name = media_name(&data)?;
        let original = safe_child(&safe_child(&root, "saved-media")?, name)?;
        let view = directory(&root, "phone-view")?;
        Ok(PhoneTarget::File(viewer_copy(&view, &original, name, id)?))
    }
}
