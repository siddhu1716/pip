use pip_core::Library;
use rusqlite::{params, Connection};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};
use tempfile::tempdir;
const PNG: &[u8] = include_bytes!("fixtures/screenshot.png");
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn legacy(path: &Path) -> Connection {
    fs::create_dir_all(path.join("saved-media")).unwrap();
    let db = Connection::open(path.join("journal.sqlite")).unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL;
        CREATE TABLE saves(id TEXT PRIMARY KEY,kind TEXT,source TEXT,title TEXT,note TEXT,project TEXT,ocr TEXT,added TEXT,visited TEXT,analysis TEXT);
        CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE source_event(artefact TEXT,origin TEXT,recorded_at TEXT);
        CREATE TABLE project_checkpoint(id TEXT PRIMARY KEY,project TEXT,created_at TEXT,goal TEXT,state TEXT,blocker TEXT,resources TEXT,next_step TEXT,supersedes_id TEXT);
        INSERT INTO settings VALUES('pair','fixture-secret-only');
        INSERT INTO project_checkpoint VALUES('prior','Lamp','2026-01-01T10:00:00Z','Goal','Open','','','Read draft',NULL),
            ('latest','Lamp','2026-01-01T11:00:00Z','Goal','Open','Metal','A','Measure hinge','prior');").unwrap();
    let id = digest(PNG);
    let filename = format!("{id}.png");
    fs::write(path.join("saved-media").join(&filename), PNG).unwrap();
    db.execute("INSERT INTO saves VALUES(?1,'Image',?2,'Original hinge.png','Keep brass hinge','Lamp','Hinge OCR','2026-01-01T10:00:00Z','','Blue arm')",params![id,filename]).unwrap();
    for origin in ["Phone", "Pip"] {
        db.execute(
            "INSERT INTO source_event VALUES(?1,?2,'2026-01-01T10:00:00Z')",
            params![id, origin],
        )
        .unwrap();
    }
    let link = "https://example.com/hinge";
    db.execute("INSERT INTO saves VALUES(?1,'Link',?2,'Part link','Vendor','Lamp','','2026-01-01T12:00:00Z','','')",params![digest(link.as_bytes()),link]).unwrap();
    db.execute("INSERT INTO saves VALUES(?1,'Note','Original note body','Hinge note','Desk','Lamp','','2026-01-01T12:00:00Z','','')",[digest(b"note\0Original note body")]).unwrap();
    db
}
#[test]
fn import_a_consistent_profile_then_retry_and_undo_without_losing_new_work() {
    let dir = tempdir().unwrap();
    let from = dir.path().join("old");
    let to = dir.path().join("new");
    let writer = legacy(&from);
    writer.execute("INSERT INTO settings VALUES('cli_sessions',?1)",[r#"{"Lamp work":["Claude","C:/work/lamp","abc"],"Other":["Copilot","C:/work/second","def"]}"#]).unwrap();
    let library = Library::open(&to).unwrap();
    let report = library.import_legacy_profile(&from).unwrap();
    assert_eq!(
        library.legacy_cli_links("Claude").unwrap(),
        vec![("Lamp work".into(), "C:/work/lamp".into(), "abc".into())]
    );
    assert_eq!(report.saves, 3);
    assert_eq!(report.checkpoints, 2);
    let backup = to.join("legacy-backups").join(&report.backup_name);
    let backup_db = Connection::open(backup.join("journal.sqlite")).unwrap();
    assert_eq!(
        backup_db
            .query_row("SELECT count(*) FROM saves", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        3
    );
    fs::remove_file(
        from.join("saved-media")
            .join(format!("{}.png", digest(PNG))),
    )
    .unwrap();
    assert_eq!(library.import_legacy_profile(&from).unwrap().id, report.id);
    drop(library);
    let library = Library::open(&to).unwrap();
    let found = library.search_legacy_items("brass hinge").unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(
        library
            .search_legacy_items("the hinge, brass?")
            .unwrap()
            .len(),
        1
    );
    assert_eq!(found[0].id, digest(PNG));
    assert_eq!(found[0].origins.len(), 2);
    assert_eq!(found[0].analysis, "Blue arm");
    assert_eq!(
        fs::read(library.legacy_original(report.id, &found[0].id).unwrap()).unwrap(),
        PNG
    );
    assert_eq!(
        library.search_legacy_items("Original note body").unwrap()[0].source,
        "Original note body"
    );
    assert_eq!(
        library
            .legacy_link(
                report.id,
                &library.search_legacy_items("Vendor").unwrap()[0].id
            )
            .unwrap(),
        "https://example.com/hinge"
    );
    let db = Connection::open(to.join("screenshot-library.sqlite3")).unwrap();
    assert_eq!(
        db.query_row(
            "SELECT supersedes_id FROM work_checkpoints WHERE id='latest'",
            [],
            |r| r.get::<_, String>(0)
        )
        .unwrap(),
        "prior"
    );
    let picked = dir.path().join("new.png");
    fs::write(&picked, PNG).unwrap();
    let fresh = library
        .save_screenshot(&picked, "Fresh", "Independent work")
        .unwrap();
    library.rollback_legacy_import(report.id).unwrap();
    assert!(library.search_legacy_items("").unwrap().is_empty());
    assert_eq!(fs::read(library.original(&fresh.id).unwrap()).unwrap(), PNG);
    assert!(backup.join("journal.sqlite").is_file());
    assert_eq!(
        writer
            .query_row("SELECT value FROM settings WHERE key='pair'", [], |r| {
                r.get::<_, String>(0)
            })
            .unwrap(),
        "fixture-secret-only"
    );
    assert!(!fs::read(to.join("screenshot-library.sqlite3"))
        .unwrap()
        .windows(19)
        .any(|v| v == b"fixture-secret-only"));
}
#[test]
fn missing_media_names_the_failed_original_and_leaves_no_partial_import() {
    let dir = tempdir().unwrap();
    let from = dir.path().join("old");
    let _db = legacy(&from);
    let path = from
        .join("saved-media")
        .join(format!("{}.png", digest(PNG)));
    fs::remove_file(&path).unwrap();
    let library = Library::open(&dir.path().join("new")).unwrap();
    let error = library
        .import_legacy_profile(&from)
        .unwrap_err()
        .to_string();
    assert!(error.contains("Original hinge.png"), "{error}");
    assert!(library.search_legacy_items("").unwrap().is_empty());
    assert!(library.latest_legacy_import().unwrap().is_none());
    fs::write(path, PNG).unwrap();
    assert_eq!(library.import_legacy_profile(&from).unwrap().saves, 3);
}

#[test]
fn upgrading_a_real_v1_capture_preserves_its_id_record_and_bytes() {
    let root = tempdir().unwrap();
    let db = Connection::open(root.path().join("screenshot-library.sqlite3")).unwrap();
    db.execute_batch(include_str!("../src/schema.sql")).unwrap();
    let id = digest(PNG);
    db.execute(
        "INSERT INTO originals VALUES(?1,'png',?2)",
        params![id, PNG],
    )
    .unwrap();
    db.execute("INSERT INTO captures VALUES(53,?1,'old.png','Desk','retain it','Desktop file picker',500,'retain it')",[&id]).unwrap();
    drop(db);
    let library = Library::open(root.path()).unwrap();
    let hits = library.search("retain it").unwrap();
    assert_eq!(hits[0].capture_id, 53);
    assert_eq!(hits[0].id, id);
    assert_eq!(fs::read(library.original(&id).unwrap()).unwrap(), PNG);
    let db = Connection::open(root.path().join("screenshot-library.sqlite3")).unwrap();
    assert_eq!(
        db.query_row("PRAGMA user_version", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        2
    );
}

#[test]
fn old_events_infer_lineage_expired_focus_and_undo_preserves_new_descendants() {
    let root = tempdir().unwrap();
    let from = root.path().join("old");
    fs::create_dir(&from).unwrap();
    let db = Connection::open(from.join("journal.sqlite")).unwrap();
    db.execute_batch("CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
        INSERT INTO settings VALUES('project','Lamp'),('next','Connect'),
            ('pair','sensitive-pair'),('focus_since','2020-01-05T10:00:00Z'),('focus_deadline','1578219900.75');
        CREATE TABLE events(uid TEXT,time TEXT,kind TEXT,project TEXT,body TEXT);
        INSERT INTO events VALUES('old-1','2020-01-01T09:00:00Z','Checkpoint','Lamp','Plan'),
            ('old-2','2020-01-02T09:00:00Z','Checkpoint','Lamp','Connect'),
            ('other','2020-01-02T09:00:00Z','Private journal','Lamp','Not selected');
        CREATE TABLE saves(id TEXT PRIMARY KEY,kind TEXT,source TEXT);").unwrap();
    let native = root.path().join("desk");
    let library = Library::open(&native).unwrap();
    let summary = library.import_legacy_profile(&from).unwrap();
    let state = library.work_state(1800000000).unwrap();
    assert_eq!(state.resumed.unwrap().id, "old-2");
    let focus = state.focus.unwrap();
    assert_eq!(focus.ended_at, Some(focus.deadline));
    let fresh = Connection::open(native.join("screenshot-library.sqlite3")).unwrap();
    fresh
        .execute(
            "INSERT INTO work_checkpoints(id,project,next_step,created_at,supersedes_id)
        VALUES('fresh','Lamp','Measure',1800000001,'old-2')",
            [],
        )
        .unwrap();
    library.rollback_legacy_import(summary.id).unwrap();
    assert_eq!(
        fresh
            .query_row("SELECT count(*) FROM work_checkpoints", [], |r| r
                .get::<_, i64>(0))
            .unwrap(),
        3
    );
    assert_eq!(
        fresh
            .query_row(
                "SELECT supersedes_id FROM work_checkpoints WHERE id='old-2'",
                [],
                |r| r.get::<_, String>(0)
            )
            .unwrap(),
        "old-1"
    );
    assert_eq!(
        fresh
            .query_row("SELECT count(*) FROM work_focus", [], |r| r
                .get::<_, i64>(0))
            .unwrap(),
        0
    );
    assert!(library.latest_legacy_import().unwrap().is_none());
}

#[test]
fn scopes_each_import_and_works_after_moving_its_safety_backup() {
    let root = tempdir().unwrap();
    let to = root.path().join("desk");
    let library = Library::open(&to).unwrap();
    let canonical = "https://www.instagram.com/p/A1";
    let id = digest(canonical.as_bytes());
    let mut imported = Vec::new();
    for (n, link) in [
        ("first", "https://instagram.com/reel/A1/"),
        ("second", "https://www.instagram.com/p/A1/"),
    ] {
        let path = root.path().join(n);
        let db = legacy(&path);
        db.execute(
            "UPDATE saves SET id=?1,source=?2 WHERE kind='Link'",
            params![id, link],
        )
        .unwrap();
        let report = library.import_legacy_profile(&path).unwrap();
        fs::rename(
            to.join("legacy-backups").join(&report.backup_name),
            root.path().join(&report.backup_name),
        )
        .unwrap();
        assert_eq!(
            fs::read(library.legacy_original(report.id, &digest(PNG)).unwrap()).unwrap(),
            PNG
        );
        imported.push((report.id, link));
    }
    for (batch, link) in &imported {
        assert_eq!(library.legacy_link(*batch, &id).unwrap(), *link);
    }
    library.rollback_legacy_import(imported[0].0).unwrap();
    assert!(library.legacy_link(imported[0].0, &id).is_err());
    assert_eq!(
        library.legacy_link(imported[1].0, &id).unwrap(),
        imported[1].1
    );
    assert!(library
        .search_legacy_items("Vendor")
        .unwrap()
        .iter()
        .all(|r| r.import_id == imported[1].0));
}

#[test]
fn unsafe_paths_and_uncommitted_backups_are_rejected_or_recovered() {
    let root = tempdir().unwrap();
    let from = root.path().join("old");
    let db = legacy(&from);
    let to = root.path().join("desk");
    let library = Library::open(&to).unwrap();
    db.execute(
        "UPDATE saves SET source='../outside.png' WHERE kind='Image'",
        [],
    )
    .unwrap();
    assert!(library.import_legacy_profile(&from).is_err());
    assert!(library.search_legacy_items("").unwrap().is_empty());
    let stage = to.join("legacy-backups/profile-incomplete");
    fs::create_dir_all(&stage).unwrap();
    fs::write(stage.join(".pip-import"), "profile-incomplete").unwrap();
    fs::write(stage.join("journal.sqlite"), b"interrupted backup").unwrap();
    let unrelated = to.join("legacy-backups/profile-owner-copy");
    fs::create_dir_all(&unrelated).unwrap();
    drop(library);
    let library = Library::open(&to).unwrap();
    assert!(!stage.exists());
    assert!(unrelated.exists());
    assert!(library.import_legacy_profile(&unrelated).is_err());
}

#[cfg(unix)]
#[test]
fn reject_a_symlinked_managed_media_file_even_with_the_right_hash() {
    let root = tempdir().unwrap();
    let from = root.path().join("old");
    let _db = legacy(&from);
    let outside = root.path().join("outside.png");
    let managed = from
        .join("saved-media")
        .join(format!("{}.png", digest(PNG)));
    fs::rename(&managed, &outside).unwrap();
    std::os::unix::fs::symlink(&outside, &managed).unwrap();
    let desk = Library::open(&root.path().join("desk")).unwrap();
    let err = desk.import_legacy_profile(&from).unwrap_err().to_string();
    assert!(err.contains("Original hinge.png"));
    assert_eq!(fs::read(outside).unwrap(), PNG);
    assert!(desk.latest_legacy_import().unwrap().is_none());
}
#[test]
fn late_write_failure_rolls_back_staging_then_backup_can_restore_the_entire_profile() {
    let root = tempdir().unwrap();
    let source = root.path().join("old");
    let from_db = legacy(&source);
    from_db.execute_batch("CREATE VIRTUAL TABLE saves_fts USING fts5(title,note,content='saves',content_rowid='rowid');
        INSERT INTO saves_fts(saves_fts) VALUES('rebuild');").unwrap();
    let target = root.path().join("desk");
    let desk = Library::open(&target).unwrap();
    let dest_db = Connection::open(target.join("screenshot-library.sqlite3")).unwrap();
    dest_db
        .execute_batch(
            "CREATE TRIGGER fail_after_copy BEFORE UPDATE OF saves ON legacy_imports
        BEGIN SELECT RAISE(ABORT,'interrupted migration write'); END;",
        )
        .unwrap();
    let pip_core::LibraryError::Database(cause) = desk.import_legacy_profile(&source).unwrap_err()
    else {
        panic!("expected an interrupted SQLite write")
    };
    assert!(
        cause.to_string().contains("interrupted migration write"),
        "{cause}"
    );
    assert!(desk.latest_legacy_import().unwrap().is_none());
    assert!(desk.search_legacy_items("").unwrap().is_empty());
    for parent in ["legacy-backups", "legacy-media"] {
        assert_eq!(fs::read_dir(target.join(parent)).unwrap().count(), 0);
    }
    assert_eq!(
        dest_db
            .query_row("SELECT count(*) FROM work_checkpoints", [], |r| r
                .get::<_, i64>(0))
            .unwrap(),
        0
    );
    dest_db
        .execute_batch("DROP TRIGGER fail_after_copy")
        .unwrap();
    let imported = desk.import_legacy_profile(&source).unwrap();
    desk.rollback_legacy_import(imported.id).unwrap();
    let moved_backup = root.path().join("safety-copy");
    fs::rename(
        target.join("legacy-backups").join(&imported.backup_name),
        &moved_backup,
    )
    .unwrap();
    let restored = desk.import_legacy_profile(&moved_backup).unwrap();
    assert_eq!((restored.saves, restored.checkpoints), (3, 2));
    assert_eq!(
        desk.search_legacy_items("Phone").unwrap()[0].origins.len(),
        2
    );
    assert_eq!(
        fs::read(desk.legacy_original(restored.id, &digest(PNG)).unwrap()).unwrap(),
        PNG
    );
}
#[test]
fn malformed_legacy_data_fails_integrity_checks_before_import() {
    let root = tempdir().unwrap();
    let source = root.path().join("old");
    let db = legacy(&source);
    db.execute_batch("PRAGMA foreign_keys=OFF;CREATE TABLE checkpoint_resource(id TEXT REFERENCES project_checkpoint(id));
        INSERT INTO checkpoint_resource VALUES('missing-version');").unwrap();
    let target = root.path().join("desk");
    let desk = Library::open(&target).unwrap();
    let err = desk.import_legacy_profile(&source).unwrap_err().to_string();
    assert!(err.contains("foreign key"), "{err}");
    assert!(desk.latest_legacy_import().unwrap().is_none());
}
#[test]
fn an_imported_url_must_be_an_explicit_web_address() {
    let root = tempdir().unwrap();
    let source = root.path().join("old");
    let db = legacy(&source);
    let desk = Library::open(&root.path().join("desk")).unwrap();
    for raw in [
        " http://example.com",
        "https:example.com",
        "file:///sample.png",
    ] {
        db.execute("UPDATE saves SET source=?1 WHERE kind='Link'", [raw])
            .unwrap();
        assert!(desk.import_legacy_profile(&source).is_err(), "{raw}");
        assert!(desk.latest_legacy_import().unwrap().is_none());
    }
}

#[cfg(windows)]
#[test]
fn a_windows_media_junction_cannot_escape_the_selected_profile() {
    let root = tempdir().unwrap();
    let source = root.path().join("old");
    let _db = legacy(&source);
    let outside = root.path().join("outside");
    fs::rename(source.join("saved-media"), &outside).unwrap();
    let junction = std::process::Command::new("cmd.exe")
        .args(["/d", "/c", "mklink", "/J", "saved-media", "..\\outside"])
        .current_dir(&source)
        .output()
        .unwrap();
    assert!(
        junction.status.success(),
        "{}",
        String::from_utf8_lossy(&junction.stderr)
    );
    let desk = Library::open(&root.path().join("desk")).unwrap();
    let err = desk.import_legacy_profile(&source).unwrap_err().to_string();
    assert!(err.contains("Original hinge.png"), "{err}");
    assert!(desk.latest_legacy_import().unwrap().is_none());
    assert_eq!(
        fs::read(outside.join(format!("{}.png", digest(PNG)))).unwrap(),
        PNG
    );
}

#[test]
fn completed_backup_survives_restoring_a_desk_database_from_before_the_import() {
    let root = tempdir().unwrap();
    let from = root.path().join("old");
    let _db = legacy(&from);
    let to = root.path().join("desk");
    let library = Library::open(&to).unwrap();
    let fresh_db = root.path().join("before.sqlite");
    let db_path = to.join("screenshot-library.sqlite3");
    let db = Connection::open(&db_path).unwrap();
    db.backup(rusqlite::MAIN_DB, &fresh_db, rusqlite::backup::NO_PROGRESS)
        .unwrap();
    drop(db);
    let receipt = library.import_legacy_profile(&from).unwrap();
    let backup = to.join("legacy-backups").join(&receipt.backup_name);
    drop(library);
    let snapshot = Connection::open(&fresh_db).unwrap();
    snapshot
        .backup(rusqlite::MAIN_DB, &db_path, rusqlite::backup::NO_PROGRESS)
        .unwrap();
    let reopened = Library::open(&to).unwrap();
    assert!(reopened.latest_legacy_import().unwrap().is_none());
    assert!(backup.join("journal.sqlite").is_file());
    assert_eq!(
        fs::read(
            backup
                .join("saved-media")
                .join(format!("{}.png", digest(PNG)))
        )
        .unwrap(),
        PNG
    );
}
