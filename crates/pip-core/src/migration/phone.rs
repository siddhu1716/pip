//! The paired phone library inside this Desk profile. The Desk reads it in place, and
//! its phone receiver writes captures with the rules of the Python transports.
use super::*;

mod inbox;
pub use inbox::{Capture, PhoneInbox, Saved};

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

    /// Latest distinct items actually received from the paired phone on a local calendar date.
    pub fn phone_brief(&self, day: &str) -> Result<Vec<String>> {
        if day.len() != 10
            || !day.bytes().enumerate().all(|(i, b)| match i {
                4 | 7 => b == b'-',
                _ => b.is_ascii_digit(),
            })
        {
            return Err(error("Invalid briefing date."));
        }
        let Some((_, db)) = self.phone_db()? else {
            return Ok(vec![]);
        };
        let mut stmt = db.prepare("SELECT substr(COALESCE(NULLIF(trim(s.title),''),s.kind),1,100)
            FROM source_event e JOIN phone_work w ON w.save_id=e.artefact JOIN saves s ON s.id=w.save_id
            WHERE e.origin IN ('iMessage','Telegram','Phone app')
            AND julianday(e.recorded_at)>=julianday(?1,'utc')
            AND julianday(e.recorded_at)<julianday(?1,'+1 day','utc')
            GROUP BY s.id ORDER BY max(julianday(e.recorded_at)) DESC,s.id LIMIT 3")?;
        let items = stmt.query_map([day], |r| r.get(0))?;
        Ok(items.collect::<rusqlite::Result<_>>()?)
    }

    pub fn search_phone_items(&self, query: &str) -> Result<Vec<LegacyItem>> {
        let Some((_, db)) = self.phone_db()? else {
            return Ok(vec![]);
        };
        search(&db, query, 100)
    }
}

/// Phone shares that match a query, best text match first. An empty query lists the newest.
fn search(db: &Connection, query: &str, limit: u32) -> Result<Vec<LegacyItem>> {
    let terms: Vec<_> = query
        .split(|c: char| !c.is_alphanumeric())
        .filter(|s| !s.is_empty())
        .take(32)
        .map(|s| format!("\"{}\"", s.chars().take(100).collect::<String>()))
        .collect();
    if !query.trim().is_empty() && terms.is_empty() {
        return Ok(vec![]);
    }
    let mut sql = format!(
        "SELECT {FIELDS},t.topic,
            (SELECT recorded_at FROM source_event WHERE artefact=s.id AND origin='Telegram'),
            (SELECT recorded_at FROM source_event WHERE artefact=s.id AND origin='iMessage'),
            (SELECT recorded_at FROM source_event WHERE artefact=s.id AND origin='Phone app')
            FROM "
    );
    let mut bindings = vec![];
    if terms.is_empty() {
        sql.push_str("saves s");
    } else {
        // Start from the best matches, ranked with the receiver's own field weights.
        // A topic-only match follows the text matches.
        sql.push_str("(SELECT hit,min(score) AS score FROM (
                SELECT * FROM (SELECT saves_fts.rowid AS hit,bm25(saves_fts,4,5,2,2,3,1) AS score
                    FROM saves_fts CROSS JOIN saves s2 ON s2.rowid=saves_fts.rowid
                    CROSS JOIN phone_work w2 ON w2.save_id=s2.id
                    WHERE saves_fts MATCH ?1 ORDER BY score,s2.added DESC,s2.rowid DESC LIMIT 100)
                UNION ALL SELECT * FROM (SELECT s2.rowid,NULL FROM phone_topic t2 JOIN saves s2 ON s2.id=t2.save_id
                    JOIN phone_work w2 ON w2.save_id=s2.id
                    WHERE t2.topic=?2 ORDER BY s2.added DESC,s2.rowid DESC LIMIT 100)
                ) GROUP BY hit) m CROSS JOIN saves s ON s.rowid=m.hit");
        bindings.extend([terms.join(" OR "), query.trim().to_lowercase()]);
    }
    sql.push_str(
        " JOIN phone_work w ON w.save_id=s.id LEFT JOIN phone_topic t ON t.save_id=s.id ORDER BY ",
    );
    if !terms.is_empty() {
        sql.push_str("m.score IS NULL,m.score,");
    }
    sql.push_str(&format!("s.added DESC,s.rowid DESC LIMIT {limit}"));
    let mut stmt = db.prepare(&sql)?;
    let rows = stmt.query_map(rusqlite::params_from_iter(bindings), |r| {
        let mut row = item(r)?;
        row.topic = r.get(10)?;
        for (index, origin) in [(11, "Telegram"), (12, "iMessage"), (13, "Phone app")] {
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

impl Library {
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
