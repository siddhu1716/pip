//! Local provider metadata. No conversation content or executable paths are stored.
//! A Claude Code permission request waiting for a phone keeps its one-line detail until it is
//! answered, withdrawn or expired.
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::{
    path::{Path, PathBuf},
    time::Duration,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Source {
    Codex,
    Claude,
    Copilot,
    VsCode,
}
impl Source {
    pub const ALL: [Self; 4] = [Self::Codex, Self::Claude, Self::Copilot, Self::VsCode];
    pub fn name(self) -> &'static str {
        match self {
            Self::Codex => "codex",
            Self::Claude => "claude",
            Self::Copilot => "copilot",
            Self::VsCode => "vsCode",
        }
    }
    fn parse(value: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|s| s.name() == value)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Status {
    Unknown,
    Working,
    NeedsInput,
    TurnFinished,
    TaskComplete,
    Interrupted,
    Failed,
    Idle,
}
const STATES: [Status; 8] = [
    Status::Unknown,
    Status::Working,
    Status::NeedsInput,
    Status::TurnFinished,
    Status::TaskComplete,
    Status::Interrupted,
    Status::Failed,
    Status::Idle,
];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Observation {
    pub source: Source,
    pub id: String,
    pub project: String,
    pub title: String,
    pub status: Status,
    pub at: i64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub editor_scheme: Option<String>,
    #[serde(skip_deserializing, skip_serializing_if = "Option::is_none")]
    pub also_seen_in: Option<Source>,
}

fn read_observation(r: &rusqlite::Row<'_>) -> rusqlite::Result<Observation> {
    Ok(Observation {
        source: Source::parse(&r.get::<_, String>(0)?).ok_or(rusqlite::Error::InvalidQuery)?,
        id: r.get(1)?,
        project: r.get(2)?,
        title: r.get(3)?,
        status: *STATES
            .get(usize::from(r.get::<_, u8>(4)?))
            .ok_or(rusqlite::Error::InvalidQuery)?,
        at: r.get(5)?,
        editor_scheme: r.get(6)?,
        also_seen_in: r
            .get::<_, Option<String>>(7)?
            .as_deref()
            .and_then(Source::parse),
    })
}
pub struct Index {
    path: PathBuf,
}
impl Index {
    pub fn open(profile: &Path) -> rusqlite::Result<Self> {
        let index = Self {
            path: profile.join("coding-sessions.sqlite3"),
        };
        let mut db = index.connect()?;
        let tx = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        tx.execute_batch("CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS hook_sources(name TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS live_events(source TEXT NOT NULL,id TEXT NOT NULL,status TEXT NOT NULL,at INTEGER NOT NULL,PRIMARY KEY(source,id));
          CREATE TABLE IF NOT EXISTS observations(source TEXT NOT NULL, id TEXT NOT NULL, project TEXT NOT NULL,
          title TEXT NOT NULL, status INTEGER NOT NULL, at INTEGER NOT NULL, editor_scheme TEXT, PRIMARY KEY(source,id));
          CREATE TABLE IF NOT EXISTS approve_sources(name TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY, session TEXT NOT NULL, project TEXT NOT NULL,
          tool TEXT NOT NULL, detail TEXT NOT NULL, risk TEXT NOT NULL, asked INTEGER NOT NULL, expires INTEGER NOT NULL, decision TEXT);
          CREATE TABLE IF NOT EXISTS phone_watch(id INTEGER PRIMARY KEY CHECK(id=1), at INTEGER NOT NULL);")?;
        if !tx.query_row("SELECT EXISTS(SELECT 1 FROM pragma_table_info('observations') WHERE name='editor_scheme')", [], |r| r.get::<_,bool>(0))? {
            tx.execute_batch("ALTER TABLE observations ADD COLUMN editor_scheme TEXT")?;
        }
        tx.commit()?;
        Ok(index)
    }
    fn connect(&self) -> rusqlite::Result<Connection> {
        let db = Connection::open(&self.path)?;
        db.busy_timeout(Duration::from_secs(3))?;
        // Deleted approval details are overwritten, not left in free pages.
        db.pragma_update(None, "secure_delete", true)?;
        Ok(db)
    }
    pub fn enabled(&self) -> rusqlite::Result<Vec<Source>> {
        let conn = self.connect()?;
        let mut q = conn.prepare("SELECT name FROM sources ORDER BY name")?;
        let names = q
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        Ok(names.iter().filter_map(|v| Source::parse(v)).collect())
    }
    pub fn enable(&self, source: Source, on: bool) -> rusqlite::Result<()> {
        let mut db = self.connect()?;
        let tx = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        if on {
            tx.execute("INSERT OR IGNORE INTO sources VALUES(?)", [source.name()])?;
        } else {
            tx.execute("DELETE FROM sources WHERE name=?", [source.name()])?;
            tx.execute("DELETE FROM hook_sources WHERE name=?", [source.name()])?;
            tx.execute("DELETE FROM live_events WHERE source=?", [source.name()])?;
            tx.execute("DELETE FROM observations WHERE source=?", [source.name()])?;
            if source == Source::Claude {
                tx.execute_batch("DELETE FROM approve_sources; DELETE FROM approvals;")?;
            }
        }
        tx.commit()
    }
    pub fn hooks(&self) -> rusqlite::Result<Vec<Source>> {
        let db = self.connect()?;
        let mut q = db.prepare("SELECT name FROM hook_sources")?;
        let names = q
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        Ok(names.iter().filter_map(|s| Source::parse(s)).collect())
    }
    pub fn set_hook(&self, source: Source, on: bool) -> rusqlite::Result<()> {
        let mut db = self.connect()?;
        let tx = db.transaction()?;
        if on {
            tx.execute(
                "INSERT OR IGNORE INTO hook_sources SELECT name FROM sources WHERE name=?",
                [source.name()],
            )?;
        } else {
            tx.execute("DELETE FROM hook_sources WHERE name=?", [source.name()])?;
            tx.execute("DELETE FROM live_events WHERE source=?", [source.name()])?;
            if source == Source::Claude {
                tx.execute_batch("DELETE FROM approve_sources; DELETE FROM approvals;")?;
            }
        }
        tx.commit()
    }
    pub fn replace(&self, source: Source, rows: &[Observation]) -> rusqlite::Result<()> {
        let mut db = self.connect()?;
        let tx = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        if !tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM sources WHERE name=?)",
            [source.name()],
            |r| r.get::<_, bool>(0),
        )? {
            return Err(rusqlite::Error::InvalidQuery);
        }
        tx.execute_batch("CREATE TEMP TABLE seen(id TEXT PRIMARY KEY) WITHOUT ROWID")?;
        {
            let mut seen = tx.prepare("INSERT OR IGNORE INTO seen VALUES(?)")?;
            let mut insert=tx.prepare("INSERT INTO observations(source,id,project,title,status,at,editor_scheme) VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(source,id) DO UPDATE SET
                  project=CASE WHEN excluded.project='' THEN observations.project ELSE excluded.project END,
                  title=excluded.title,editor_scheme=excluded.editor_scheme,
                  status=CASE WHEN excluded.status=0 OR excluded.at<observations.at THEN observations.status ELSE excluded.status END,
                  at=CASE WHEN excluded.status=0 AND observations.status!=0 THEN observations.at ELSE MAX(excluded.at,observations.at) END
                WHERE excluded.editor_scheme IS NOT observations.editor_scheme OR excluded.project!=observations.project OR excluded.title!=observations.title OR
                  (excluded.status=0 AND observations.status=0 AND excluded.at>observations.at) OR
                  (excluded.status!=0 AND excluded.at>=observations.at AND
                   (excluded.status!=observations.status OR excluded.at!=observations.at))")?;
            for row in rows {
                if row.source != source
                    || row.id.is_empty()
                    || row.id.len() > 256
                    || row.project.len() > 32768
                    || row.title.len() > 2048
                    || row.editor_scheme.as_deref().is_some_and(|s| {
                        source != Source::VsCode
                            || !matches!(s, "copilotcli" | "copilot-cli" | "agent-host-copilotcli")
                    })
                {
                    return Err(rusqlite::Error::InvalidQuery);
                }
                seen.execute([&row.id])?;
                insert.execute(params![
                    source.name(),
                    row.id,
                    row.project,
                    row.title,
                    row.status as u8,
                    row.at,
                    row.editor_scheme
                ])?;
            }
        }
        tx.execute(
            "DELETE FROM observations WHERE source=? AND id NOT IN (SELECT id FROM seen)",
            [source.name()],
        )?;
        tx.commit()
    }
    pub fn rows(&self) -> rusqlite::Result<Vec<Observation>> {
        let db = self.connect()?;
        let mut q=db.prepare("WITH activity AS (
           SELECT o.source,o.id,o.title,o.project,o.editor_scheme,
             CASE WHEN l.at>=o.at THEN CASE l.status WHEN 'needsInput' THEN 2 WHEN 'working' THEN 1
             WHEN 'turnFinished' THEN 3 WHEN 'interrupted' THEN 5 WHEN 'failed' THEN 6 WHEN 'idle' THEN 7 ELSE 0 END
             ELSE o.status END AS status,MAX(o.at,COALESCE(l.at,0)) AS at
           FROM observations o LEFT JOIN live_events l ON l.source=o.source AND l.id=o.id),
           ranked AS (SELECT *, row_number() OVER (
           PARTITION BY CASE WHEN source='vsCode' THEN 'copilot' ELSE source END,id
           ORDER BY (status!=0) DESC,at DESC,source ASC) AS rank FROM activity)
           SELECT r.source,r.id,r.project,r.title,
             -- Activity unheard of for half an hour is no longer claimed. A waiting prompt still waits.
             CASE WHEN r.status=1 AND r.at<CAST(strftime('%s','now') AS INTEGER)-1800 THEN 0 ELSE r.status END,
             r.at,r.editor_scheme,peer.source
           FROM ranked r LEFT JOIN observations peer ON peer.id=r.id
             AND peer.source=CASE r.source WHEN 'copilot' THEN 'vsCode' WHEN 'vsCode' THEN 'copilot' END
           WHERE r.rank=1 ORDER BY (r.status=2) DESC,r.at DESC,r.title,r.id")?;
        let rows = q.query_map([], read_observation)?.collect();
        rows
    }

    /// Retrieve the original provider's reopen address even when its peer supplied the latest status.
    pub fn source_row(&self, source: Source, id: &str) -> rusqlite::Result<Option<Observation>> {
        self.connect()?.query_row(
            "SELECT source,id,project,title,status,at,editor_scheme,NULL FROM observations WHERE source=? AND id=?",
            params![source.name(), id], read_observation,
        ).optional()
    }

    pub fn approvals_on(&self) -> rusqlite::Result<bool> {
        self.connect()?.query_row(
            "SELECT EXISTS(SELECT 1 FROM approve_sources WHERE name='claude')",
            [],
            |r| r.get(0),
        )
    }
    /// Phones can answer Claude Code's permission requests. Requires Claude Code's live status,
    /// whose events withdraw a request the session no longer needs.
    pub fn set_approvals(&self, on: bool) -> rusqlite::Result<()> {
        let mut db = self.connect()?;
        let tx = db.transaction()?;
        if on {
            tx.execute(
                "INSERT OR IGNORE INTO approve_sources SELECT name FROM hook_sources WHERE name='claude'",
                [],
            )?;
        } else {
            tx.execute_batch("DELETE FROM approve_sources; DELETE FROM approvals;")?;
        }
        tx.commit()
    }
    /// The requests a phone can still answer, or `None` while the option is off. Each call
    /// records that a phone is watching, which is when the hook waits for an answer.
    pub fn waiting(&self, now: i64) -> rusqlite::Result<Option<Vec<Approval>>> {
        let mut db = self.connect()?;
        let tx = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        if !tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM approve_sources WHERE name='claude')",
            [],
            |r| r.get::<_, bool>(0),
        )? {
            return Ok(None);
        }
        tx.execute(
            "INSERT INTO phone_watch(id,at) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET at=excluded.at",
            [now],
        )?;
        // A hook that was stopped can't remove its own request. The grace keeps a late answer readable.
        tx.execute("DELETE FROM approvals WHERE expires<?", [now - 15])?;
        let found = tx
            .prepare(
                "SELECT a.id,a.project,COALESCE(o.title,''),a.tool,a.detail,a.risk,a.expires FROM approvals a
                 LEFT JOIN observations o ON o.source='claude' AND o.id=a.session
                 WHERE a.decision IS NULL AND a.expires>? ORDER BY a.asked,a.id",
            )?
            .query_map([now], |r| {
                Ok(Approval {
                    id: r.get(0)?,
                    project: r.get(1)?,
                    title: r.get(2)?,
                    tool: r.get(3)?,
                    detail: r.get(4)?,
                    risk: r.get(5)?,
                    expires: r.get(6)?,
                })
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        tx.commit()?;
        Ok(Some(found))
    }
    /// Records the first answer to a request that is still waiting.
    pub fn answer(&self, id: &str, allow: bool, now: i64) -> rusqlite::Result<bool> {
        let changed = self.connect()?.execute(
            "UPDATE approvals SET decision=? WHERE id=? AND decision IS NULL AND expires>?
             AND EXISTS(SELECT 1 FROM approve_sources WHERE name='claude')",
            params![if allow { "allow" } else { "deny" }, id, now],
        )?;
        Ok(changed == 1)
    }
}

/// A Claude Code permission request waiting for an answer from a phone.
#[derive(Debug, Clone, Serialize)]
pub struct Approval {
    pub id: String,
    pub project: String,
    /// Empty until Pip has seen the session.
    pub title: String,
    pub tool: String,
    pub detail: String,
    /// "low" for read-only tools, otherwise "high".
    pub risk: String,
    pub expires: i64,
}
