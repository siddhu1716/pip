use super::{Library, LibraryError, Result};
use rusqlite::{params, Connection, OptionalExtension, Row, Transaction, TransactionBehavior};
use serde::Serialize;

pub const SCHEMA: &str = "
    CREATE TABLE work_checkpoints(
        id TEXT PRIMARY KEY NOT NULL, project TEXT NOT NULL, next_step TEXT NOT NULL,
        goal TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '',
        blocker TEXT NOT NULL DEFAULT '', resources TEXT NOT NULL DEFAULT '',
        created_at INTEGER,
        supersedes_id TEXT REFERENCES work_checkpoints(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
    );
    CREATE INDEX work_project_versions ON work_checkpoints(project, created_at);
    CREATE INDEX work_previous_version ON work_checkpoints(supersedes_id);
    CREATE TABLE work_cursor(
        singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
        checkpoint_id TEXT REFERENCES work_checkpoints(id) ON DELETE SET NULL
    );
    CREATE TABLE work_focus(
        id TEXT PRIMARY KEY NOT NULL, checkpoint_id TEXT NOT NULL REFERENCES work_checkpoints(id) ON DELETE RESTRICT,
        started_at INTEGER NOT NULL, deadline INTEGER NOT NULL CHECK(deadline >= started_at),
        ended_at INTEGER CHECK(ended_at BETWEEN started_at AND deadline)
    );
    CREATE UNIQUE INDEX one_active_work_focus ON work_focus((1)) WHERE ended_at IS NULL;
";

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Checkpoint {
    pub id: String,
    pub project: String,
    pub next_step: String,
    pub goal: String,
    pub state: String,
    pub blocker: String,
    pub resources: String,
    pub created_at: Option<i64>,
    pub supersedes_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Focus {
    pub id: String,
    pub checkpoint: Checkpoint,
    pub started_at: i64,
    pub deadline: i64,
    pub ended_at: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct WorkState {
    pub checkpoints: Vec<Checkpoint>,
    pub resumed: Option<Checkpoint>,
    pub focus: Option<Focus>,
}

const COLUMNS: &str =
    "id, project, next_step, goal, state, blocker, resources, created_at, supersedes_id";
const HEADS: &str = "WITH heads AS (
    SELECT c.*, ROW_NUMBER() OVER (PARTITION BY project ORDER BY
        NOT EXISTS (SELECT 1 FROM work_checkpoints child WHERE child.supersedes_id = c.id) DESC,
        created_at DESC, c.rowid DESC) AS rank FROM work_checkpoints c
)";

fn read_checkpoint(row: &Row<'_>) -> rusqlite::Result<Checkpoint> {
    Ok(Checkpoint {
        id: row.get(0)?,
        project: row.get(1)?,
        next_step: row.get(2)?,
        goal: row.get(3)?,
        state: row.get(4)?,
        blocker: row.get(5)?,
        resources: row.get(6)?,
        created_at: row.get(7)?,
        supersedes_id: row.get(8)?,
    })
}

fn checkpoint(db: &Connection, id: &str) -> Result<Checkpoint> {
    db.query_row(
        &format!("SELECT {COLUMNS} FROM work_checkpoints WHERE id=?1"),
        [id],
        read_checkpoint,
    )
    .optional()?
    .ok_or(LibraryError::Input("Choose a saved checkpoint."))
}

fn select_checkpoint(db: &Connection, id: &str) -> rusqlite::Result<usize> {
    db.execute(
        "INSERT INTO work_cursor(singleton,checkpoint_id) VALUES(1,?1)
         ON CONFLICT(singleton) DO UPDATE SET checkpoint_id=excluded.checkpoint_id",
        [id],
    )
}

fn read_state(db: &Connection) -> Result<WorkState> {
    let mut statement = db.prepare(&format!(
        "{HEADS} SELECT {COLUMNS} FROM heads WHERE rank=1 ORDER BY created_at DESC,project COLLATE NOCASE,project",
    ))?;
    let checkpoints = statement
        .query_map([], read_checkpoint)?
        .collect::<rusqlite::Result<_>>()?;
    let resumed = db
        .query_row(
            &format!(
                "SELECT {COLUMNS} FROM work_checkpoints
                  WHERE id=(SELECT checkpoint_id FROM work_cursor WHERE singleton=1)"
            ),
            [],
            read_checkpoint,
        )
        .optional()?;
    let fields = db
        .query_row(
            "SELECT id,checkpoint_id,started_at,deadline,ended_at FROM work_focus
         ORDER BY (ended_at IS NULL) DESC,started_at DESC,rowid DESC LIMIT 1",
            [],
            |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get(2)?,
                    r.get(3)?,
                    r.get(4)?,
                ))
            },
        )
        .optional()?;
    let focus = if let Some((id, checkpoint_id, started_at, deadline, ended_at)) = fields {
        Some(Focus {
            id,
            checkpoint: checkpoint(db, &checkpoint_id)?,
            started_at,
            deadline,
            ended_at,
        })
    } else {
        None
    };
    Ok(WorkState {
        checkpoints,
        resumed,
        focus,
    })
}

impl Library {
    fn change_work(
        &self,
        now: i64,
        action: impl FnOnce(&Transaction<'_>) -> Result<()>,
    ) -> Result<WorkState> {
        let mut db = self.connect(false)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute(
            "UPDATE work_focus SET ended_at=deadline WHERE ended_at IS NULL AND deadline<=?1",
            [now],
        )?;
        action(&tx)?;
        let current = read_state(&tx)?;
        tx.commit()?;
        Ok(current)
    }

    pub fn work_state(&self, now: i64) -> Result<WorkState> {
        self.change_work(now, |_| Ok(()))
    }

    pub fn save_checkpoint(
        &self,
        request_id: &str,
        project: &str,
        next_step: &str,
        now: i64,
    ) -> Result<WorkState> {
        let (project, next_step) = (project.trim(), next_step.trim());
        if request_id.trim().is_empty() || project.is_empty() || next_step.is_empty() {
            return Err(LibraryError::Input("Enter a project and a next step."));
        }
        self.change_work(now, |tx| {
            let existing = tx.query_row(
                "SELECT project,next_step FROM work_checkpoints WHERE id=?1", [request_id],
                |row| Ok((row.get::<_,String>(0)?,row.get::<_,String>(1)?)),
            ).optional()?;
            if let Some((old_project, old_step)) = existing {
                if old_project != project || old_step != next_step {
                    return Err(LibraryError::Input("This checkpoint request was already used."));
                }
                return Ok(());
            }
            let previous: Option<String> = tx.query_row(
                &format!("{HEADS} SELECT id FROM heads WHERE project=?1 AND rank=1"), [project], |r| r.get(0),
            ).optional()?;
            tx.execute(
                "INSERT INTO work_checkpoints(id,project,next_step,created_at,supersedes_id) VALUES(?1,?2,?3,?4,?5)",
                params![request_id,project,next_step,now,previous],
            )?;
            select_checkpoint(tx, request_id)?;
            Ok(())
        })
    }

    pub fn resume_checkpoint(&self, id: &str, now: i64) -> Result<WorkState> {
        self.change_work(now, |tx| {
            checkpoint(tx, id)?;
            select_checkpoint(tx, id)?;
            Ok(())
        })
    }

    pub fn start_focus(
        &self,
        request_id: &str,
        checkpoint_id: &str,
        minutes: u32,
        now: i64,
    ) -> Result<WorkState> {
        if !(1..=180).contains(&minutes) || request_id.trim().is_empty() {
            return Err(LibraryError::Input("Choose between 1 and 180 minutes."));
        }
        let seconds = i64::from(minutes) * 60;
        let deadline = now
            .checked_add(seconds)
            .ok_or(LibraryError::Input("The focus deadline is out of range."))?;
        self.change_work(now, |tx| {
            let previous = tx
                .query_row(
                    "SELECT checkpoint_id,deadline-started_at FROM work_focus WHERE id=?1",
                    [request_id],
                    |r| Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?)),
                )
                .optional()?;
            if let Some((same_checkpoint, duration)) = previous {
                if same_checkpoint != checkpoint_id || duration != seconds {
                    return Err(LibraryError::Input("This focus request was already used."));
                }
                return Ok(());
            }
            checkpoint(tx, checkpoint_id)?;
            let busy: bool = tx.query_row(
                "SELECT EXISTS(SELECT 1 FROM work_focus WHERE ended_at IS NULL)",
                [],
                |r| r.get(0),
            )?;
            if busy {
                return Err(LibraryError::Input(
                    "Finish your current focus session first.",
                ));
            }
            tx.execute(
                "INSERT INTO work_focus(id,checkpoint_id,started_at,deadline) VALUES(?1,?2,?3,?4)",
                params![request_id, checkpoint_id, now, deadline],
            )?;
            Ok(())
        })
    }

    pub fn finish_focus(&self, id: &str, now: i64) -> Result<WorkState> {
        self.change_work(now, |tx| {
            let exists: bool = tx.query_row("SELECT EXISTS(SELECT 1 FROM work_focus WHERE id=?1)", [id], |r| r.get(0))?;
            if !exists { return Err(LibraryError::Input("Choose a saved focus session.")); }
            tx.execute("UPDATE work_focus SET ended_at=max(started_at,?1) WHERE id=?2 AND ended_at IS NULL", params![now,id])?;
            Ok(())
        })
    }
}
