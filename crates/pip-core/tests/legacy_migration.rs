use pip_core::Library;
use rusqlite::{params, Connection};
use sha2::{Digest, Sha256};
use std::{fs,path::Path};
use tempfile::tempdir;
const PNG: &[u8] = include_bytes!("fixtures/screenshot.png");
fn digest(bytes: &[u8]) -> String { format!("{:x}", Sha256::digest(bytes)) }
fn legacy(path: &Path) -> Connection {
    fs::create_dir_all(path.join("saved-media")).unwrap();
    let db=Connection::open(path.join("journal.sqlite")).unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL;
        CREATE TABLE saves(id TEXT PRIMARY KEY,kind TEXT,source TEXT,title TEXT,note TEXT,project TEXT,ocr TEXT,added TEXT,visited TEXT,analysis TEXT);
        CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE source_event(artefact TEXT,origin TEXT,recorded_at TEXT);
        CREATE TABLE project_checkpoint(id TEXT PRIMARY KEY,project TEXT,created_at TEXT,goal TEXT,state TEXT,blocker TEXT,resources TEXT,next_step TEXT,supersedes_id TEXT);
        INSERT INTO settings VALUES('pair','fixture-secret-only');
        INSERT INTO project_checkpoint VALUES('prior','Lamp','2026-01-01T10:00:00Z','Goal','Open','','','Read draft',NULL),
            ('latest','Lamp','2026-01-01T11:00:00Z','Goal','Open','Metal','A','Measure hinge','prior');").unwrap();
    let id=digest(PNG); let filename=format!("{id}.png");
    fs::write(path.join("saved-media").join(&filename),PNG).unwrap();
    db.execute("INSERT INTO saves VALUES(?1,'Image',?2,'Original hinge.png','Keep brass hinge','Lamp','Hinge OCR','2026-01-01T10:00:00Z','','Blue arm')",params![id,filename]).unwrap();
    for origin in ["Phone","Pip"] { db.execute("INSERT INTO source_event VALUES(?1,?2,'2026-01-01T10:00:00Z')",params![id,origin]).unwrap(); }
    let link="https://example.com/hinge";
    db.execute("INSERT INTO saves VALUES(?1,'Link',?2,'Part link','Vendor','Lamp','','2026-01-01T12:00:00Z','','')",params![digest(link.as_bytes()),link]).unwrap();
    db.execute("INSERT INTO saves VALUES(?1,'Note','Original note body','Hinge note','Desk','Lamp','','2026-01-01T12:00:00Z','','')",[digest(b"note\0Original note body")]).unwrap();
    db
}
#[test]
fn import_a_consistent_profile_then_retry_and_undo_without_losing_new_work() {
    let dir=tempdir().unwrap();let from=dir.path().join("old");let to=dir.path().join("new");let writer=legacy(&from);
    let library=Library::open(&to).unwrap();let report=library.import_legacy_profile(&from).unwrap();
    assert_eq!(report.saves,3);assert_eq!(report.checkpoints,2);
    let backup=to.join("legacy-backups").join(&report.backup_name);
    let backup_db=Connection::open(backup.join("journal.sqlite")).unwrap();
    assert_eq!(backup_db.query_row("SELECT count(*) FROM saves",[],|r|r.get::<_,i64>(0)).unwrap(),3);
    fs::remove_file(from.join("saved-media").join(format!("{}.png",digest(PNG)))).unwrap();
    assert_eq!(library.import_legacy_profile(&from).unwrap().id,report.id);
    drop(library);let library=Library::open(&to).unwrap();
    let found=library.search_legacy_items("brass hinge").unwrap();assert_eq!(found.len(),1);
    assert_eq!(found[0].id,digest(PNG));assert_eq!(found[0].origins.len(),2);assert_eq!(found[0].analysis,"Blue arm");
    assert_eq!(fs::read(library.legacy_original(&found[0].id).unwrap()).unwrap(),PNG);
    assert_eq!(library.search_legacy_items("Original note body").unwrap()[0].source,"Original note body");
    assert_eq!(library.legacy_link(&library.search_legacy_items("Vendor").unwrap()[0].id).unwrap(),"https://example.com/hinge");
    let db=Connection::open(to.join("screenshot-library.sqlite3")).unwrap();
    assert_eq!(db.query_row("SELECT supersedes_id FROM work_checkpoints WHERE id='latest'",[],|r|r.get::<_,String>(0)).unwrap(),"prior");
    let picked=dir.path().join("new.png");fs::write(&picked,PNG).unwrap();
    let fresh=library.save_screenshot(&picked,"Fresh","Independent work").unwrap();
    library.rollback_legacy_import(report.id).unwrap();
    assert!(library.search_legacy_items("").unwrap().is_empty());assert_eq!(fs::read(library.original(&fresh.id).unwrap()).unwrap(),PNG);
    assert!(backup.join("journal.sqlite").is_file());
    assert_eq!(writer.query_row("SELECT value FROM settings WHERE key='pair'",[],|r|r.get::<_,String>(0)).unwrap(),"fixture-secret-only");
    assert!(!fs::read(to.join("screenshot-library.sqlite3")).unwrap().windows(19).any(|v|v==b"fixture-secret-only"));
}
#[test]
fn missing_media_names_the_failed_original_and_leaves_no_partial_import() {
    let dir=tempdir().unwrap();let from=dir.path().join("old");let _db=legacy(&from);
    let path=from.join("saved-media").join(format!("{}.png",digest(PNG)));fs::remove_file(&path).unwrap();
    let library=Library::open(&dir.path().join("new")).unwrap();
    let error=library.import_legacy_profile(&from).unwrap_err().to_string();
    assert!(error.contains("Original hinge.png"),"{error}");assert!(library.search_legacy_items("").unwrap().is_empty());
    assert!(library.latest_legacy_import().unwrap().is_none());
    fs::write(path,PNG).unwrap();assert_eq!(library.import_legacy_profile(&from).unwrap().saves,3);
}

