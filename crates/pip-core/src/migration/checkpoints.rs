use super::{columns, error, optional, require, Result};
use crate::work::Checkpoint;
use rusqlite::{params, Connection, OptionalExtension, Transaction};
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};

fn setting(db: &Connection, key: &str) -> Result<String> {
    // Only project, next and the current focus interval are ever requested.
    Ok(db
        .query_row("SELECT value FROM settings WHERE key=?1", [key], |r| {
            r.get(0)
        })
        .optional()?
        .unwrap_or_default())
}
fn checkpoint(
    project: String,
    next_step: String,
    id: String,
    created_at: Option<i64>,
) -> Checkpoint {
    Checkpoint {
        id,
        project,
        next_step,
        created_at,
        goal: String::new(),
        state: String::new(),
        blocker: String::new(),
        resources: String::new(),
        supersedes_id: None,
    }
}
fn source_checkpoints(src: &Connection) -> Result<Vec<Checkpoint>> {
    let fields = columns(src, "project_checkpoint")?;
    let mut rows = vec![];
    if !fields.is_empty() {
        require(&fields, &["id", "project", "next_step"])?;
        let extras = ["goal", "state", "blocker", "resources"]
            .map(|k| optional(&fields, k))
            .join(",");
        let previous = if fields.contains("supersedes_id") {
            "NULLIF(supersedes_id,'')"
        } else {
            "NULL"
        };
        let stamp = optional(&fields, "created_at");
        let mut stmt=src.prepare(&format!("SELECT id,project,next_step,{extras},unixepoch({stamp}),{previous} FROM project_checkpoint ORDER BY rowid"))?;
        rows = stmt
            .query_map([], |r| {
                Ok(Checkpoint {
                    id: r.get(0)?,
                    project: r.get(1)?,
                    next_step: r.get(2)?,
                    goal: r.get(3)?,
                    state: r.get(4)?,
                    blocker: r.get(5)?,
                    resources: r.get(6)?,
                    created_at: r.get(7)?,
                    supersedes_id: r.get(8)?,
                })
            })?
            .collect::<rusqlite::Result<_>>()?;
        if !fields.contains("supersedes_id") {
            infer_lineage(&mut rows);
        }
    }
    if rows.is_empty() {
        let fields = columns(src, "events")?;
        if !fields.is_empty() {
            require(&fields, &["kind", "project", "body"])?;
            let uid = optional(&fields, "uid");
            let stamp = optional(&fields, "time");
            let mut stmt=src.prepare(&format!("SELECT {uid},project,body,unixepoch({stamp}),rowid FROM events WHERE kind='Checkpoint' ORDER BY rowid"))?;
            rows = stmt
                .query_map([], |r| {
                    let mut id: String = r.get(0)?;
                    let project: String = r.get(1)?;
                    let step: String = r.get(2)?;
                    let stamp: Option<i64> = r.get(3)?;
                    if id.is_empty() {
                        let rowid: i64 = r.get(4)?;
                        id = format!(
                            "legacy-event-{:x}",
                            Sha256::digest(format!("{rowid}\0{project}\0{step}\0{stamp:?}"))
                        );
                    }
                    Ok(checkpoint(project, step, id, stamp))
                })?
                .collect::<rusqlite::Result<_>>()?;
            infer_lineage(&mut rows);
        }
    }
    Ok(rows)
}
fn infer_lineage(rows: &mut [Checkpoint]) {
    let mut latest = HashMap::new();
    for row in rows {
        row.supersedes_id = latest.insert(row.project.clone(), row.id.clone());
    }
}
fn verify_lineage(rows: &[Checkpoint]) -> Result<()> {
    let by_id: HashMap<_, _> = rows.iter().map(|r| (r.id.as_str(), r)).collect();
    if by_id.len() != rows.len() {
        return Err(error("Legacy checkpoints have duplicate identities."));
    }
    let mut visited = HashSet::new();
    for row in rows {
        let mut path = HashSet::new();
        let mut node = Some(row);
        while let Some(c) = node {
            if visited.contains(c.id.as_str()) {
                break;
            }
            if !path.insert(c.id.as_str()) {
                return Err(error("The legacy checkpoint history contains a cycle."));
            }
            node = if let Some(id) = c.supersedes_id.as_ref() {
                let previous = *by_id.get(id.as_str()).ok_or_else(|| {
                    error("A legacy checkpoint refers to a missing earlier version.")
                })?;
                if previous.project != c.project {
                    return Err(error(
                        "A legacy checkpoint refers to another project's history.",
                    ));
                }
                Some(previous)
            } else {
                None
            };
        }
        visited.extend(path);
    }
    Ok(())
}
pub(super) fn import(
    src: &Connection,
    dst: &Transaction<'_>,
    batch: i64,
    source_key: &str,
) -> Result<usize> {
    let settings = columns(src, "settings")?;
    let (project, step) = if !settings.is_empty() {
        require(&settings, &["key", "value"])?;
        (setting(src, "project")?, setting(src, "next")?)
    } else {
        (String::new(), String::new())
    };
    let mut rows = source_checkpoints(src)?;
    if !project.is_empty() && !step.is_empty() && !rows.iter().any(|r| r.project == project) {
        let id = format!(
            "legacy-setting-{:x}",
            Sha256::digest(format!("{project}\0{step}"))
        );
        rows.push(checkpoint(project.clone(), step.clone(), id, None));
    }
    verify_lineage(&rows)?;
    for c in &rows {
        let n=dst.execute("INSERT INTO work_checkpoints(id,project,next_step,goal,state,blocker,resources,created_at,supersedes_id)
            VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9) ON CONFLICT(id) DO NOTHING",
            params![c.id,c.project,c.next_step,c.goal,c.state,c.blocker,c.resources,c.created_at,c.supersedes_id])?;
        if n > 0 {
            dst.execute("INSERT INTO legacy_owned_checkpoints VALUES(?1)", [&c.id])?;
        } else {
            let matches:bool=dst.query_row("SELECT EXISTS (SELECT 1 FROM work_checkpoints WHERE id=?1 AND project=?2 AND next_step=?3 AND goal=?4
                AND state=?5 AND blocker=?6 AND resources=?7 AND created_at IS ?8 AND supersedes_id IS ?9)",
                params![c.id,c.project,c.next_step,c.goal,c.state,c.blocker,c.resources,c.created_at,c.supersedes_id],|r|r.get(0))?;
            if !matches {
                return Err(error(format!(
                    "A different checkpoint already uses the identity {}.",
                    c.id
                )));
            }
        }
        dst.execute(
            "INSERT INTO legacy_checkpoint_refs VALUES(?1,?2)",
            params![batch, c.id],
        )?;
    }
    let current = rows
        .iter()
        .rev()
        .find(|r| r.project == project && r.next_step == step)
        .or_else(|| rows.iter().rev().find(|r| r.project == project));
    if let Some(c) = current {
        dst.execute("INSERT INTO work_cursor(singleton,checkpoint_id) VALUES(1,?1) ON CONFLICT(singleton) DO UPDATE
            SET checkpoint_id=excluded.checkpoint_id WHERE work_cursor.checkpoint_id IS NULL",[&c.id])?;
        let start = setting(src, "focus_since")?;
        let limit = setting(src, "focus_deadline")?;
        if !start.is_empty() && !limit.is_empty() {
            let started: Option<i64> =
                src.query_row("SELECT unixepoch(?1)", [&start], |r| r.get(0))?;
            let deadline = limit
                .parse::<f64>()
                .ok()
                .filter(|d| d.is_finite() && *d > 0.0 && *d < (i64::MAX as f64))
                .map(|d| d as i64);
            let (start, deadline) = started
                .zip(deadline)
                .filter(|(s, d)| s <= d)
                .ok_or_else(|| error("The legacy focus timer has an invalid interval."))?;
            let now: i64 = dst.query_row("SELECT unixepoch()", [], |r| r.get(0))?;
            let ended = (deadline <= now).then_some(deadline);
            let active:bool=dst.query_row("SELECT EXISTS(SELECT 1 FROM work_focus WHERE ended_at IS NULL AND deadline>unixepoch())",[],|r|r.get(0))?;
            if ended.is_none() && active {
                return Err(error(
                    "Finish the current Desk focus session before importing another running timer.",
                ));
            }
            dst.execute("UPDATE work_focus SET ended_at=deadline WHERE ended_at IS NULL AND deadline<=unixepoch()",[])?;
            let id = format!("legacy-focus-{source_key}-{batch}");
            dst.execute("INSERT INTO work_focus(id,checkpoint_id,started_at,deadline,ended_at) VALUES(?1,?2,?3,?4,?5)",
                params![id,c.id,start,deadline,ended])?;
            dst.execute(
                "INSERT INTO legacy_focus_refs VALUES(?1,?2)",
                params![batch, id],
            )?;
        }
    }
    Ok(rows.len())
}
pub(super) fn undo(db: &Transaction<'_>, batch: i64) -> Result<()> {
    let focus: Option<String> = db
        .query_row(
            "SELECT focus_id FROM legacy_focus_refs WHERE import_id=?1",
            [batch],
            |r| r.get(0),
        )
        .optional()?;
    if let Some(id) = focus {
        db.execute("DELETE FROM legacy_focus_refs WHERE import_id=?1", [batch])?;
        db.execute("DELETE FROM work_focus WHERE id=?1", [id])?;
    }
    db.execute(
        "DELETE FROM legacy_checkpoint_refs WHERE import_id=?1",
        [batch],
    )?;
    // Leaf-first preserves native descendants, related focus sessions and ancestry used by another import.
    loop {
        let removed=db.execute("DELETE FROM work_checkpoints WHERE id IN (SELECT checkpoint_id FROM legacy_owned_checkpoints)
            AND NOT EXISTS(SELECT 1 FROM legacy_checkpoint_refs r WHERE r.checkpoint_id=work_checkpoints.id)
            AND NOT EXISTS(SELECT 1 FROM work_focus f WHERE f.checkpoint_id=work_checkpoints.id)
            AND NOT EXISTS(SELECT 1 FROM work_checkpoints c WHERE c.supersedes_id=work_checkpoints.id)",[])?;
        if removed == 0 {
            break;
        }
    }
    Ok(())
}
