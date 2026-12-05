use pip_core::{migration::phone::PhoneTarget, Library};
use std::{fs, path::Path, process::Command};
use tempfile::tempdir;

#[test]
fn the_best_matching_phone_share_ranks_above_newer_partial_matches() {
    let dir = tempdir().unwrap();
    let library = Library::open(dir.path()).unwrap();
    let seeded = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .args([
            "-c",
            r#"
import sys
from pathlib import Path
from phone_learning import save_share
from saved_items import SavedItems
lib = SavedItems(Path(sys.argv[1]) / 'phone-inbox')
save_share(lib, 'iMessage', 'ModuleNotFoundError: Python import error for torch', '')
for n in range(5):
    save_share(lib, 'iMessage', f'Cafe receipt {n} has an error in the total', '')
"#,
        ])
        .arg(dir.path())
        .current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."))
        .output()
        .unwrap();
    assert!(
        seeded.status.success(),
        "{}",
        String::from_utf8_lossy(&seeded.stderr)
    );
    let rows = library
        .search_phone_items("that python import error")
        .unwrap();
    assert_eq!(rows.len(), 6);
    assert_eq!(
        rows[0].source,
        "ModuleNotFoundError: Python import error for torch"
    );
}

#[test]
fn a_share_from_a_paired_phone_app_shows_its_origin_and_counts_in_the_daily_brief() {
    let dir = tempdir().unwrap();
    let library = Library::open(dir.path()).unwrap();
    let seeded = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .args([
            "-c",
            r#"
import sys
from pathlib import Path
from saved_items import SavedItems
lib = SavedItems(Path(sys.argv[1]) / 'phone-inbox')
lib.message('https://example.org/brass-hinge', 'AIML', origin='Phone app')
with lib.connection() as db:
    print(db.execute("SELECT substr(recorded_at,1,10) FROM source_event").fetchone()[0])
"#,
        ])
        .arg(dir.path())
        .current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."))
        .output()
        .unwrap();
    assert!(
        seeded.status.success(),
        "{}",
        String::from_utf8_lossy(&seeded.stderr)
    );
    let rows = library.search_phone_items("brass hinge").unwrap();
    assert_eq!(rows.len(), 1);
    let origins: Vec<_> = rows[0].origins.iter().map(|e| e.origin.as_str()).collect();
    assert_eq!(origins, ["Phone app"]);
    let day = String::from_utf8(seeded.stdout).unwrap();
    assert_eq!(library.phone_brief(day.trim()).unwrap().len(), 1);
}

#[test]
#[ignore = "100,000-share inbox benchmark, run with --ignored --nocapture"]
fn time_opening_a_large_phone_inbox() {
    use rusqlite::Connection;
    use std::time::Instant;

    let dir = tempdir().unwrap();
    let library = Library::open(dir.path()).unwrap();
    let phone = dir.path().join("phone-inbox");
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let seeded = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .args(["phone_memory.py", "--profile"])
        .arg(&phone)
        .arg("setup")
        .current_dir(repo)
        .output()
        .unwrap();
    assert!(
        seeded.status.success(),
        "{}",
        String::from_utf8_lossy(&seeded.stderr)
    );
    let db = Connection::open(phone.join("journal.sqlite")).unwrap();
    db.execute_batch(
        "
        BEGIN;
        WITH RECURSIVE records(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM records WHERE n<100000)
        INSERT INTO saves(id,kind,source,title,note,project,ocr,added)
        SELECT printf('%064x',n),'Note',printf('Seminar %d',n),printf('Lecture %d',n),
            '','AIML','',printf('%09d',n/20) FROM records;
        INSERT INTO phone_work(save_id,done) SELECT id,1 FROM saves;
        INSERT INTO source_event SELECT id,'Telegram',added FROM saves;
        COMMIT;",
    )
    .unwrap();
    for version in ["indexed", "unindexed"] {
        if version == "unindexed" {
            db.execute("DROP INDEX saves_by_added", []).unwrap();
        }
        let mut times = Vec::new();
        for _ in 0..25 {
            let start = Instant::now();
            let rows = library.search_phone_items("").unwrap();
            times.push(start.elapsed());
            assert_eq!(rows.len(), 100);
            assert_eq!(rows[0].title, "Lecture 100000");
            assert_eq!(rows[99].title, "Lecture 99901");
        }
        times.sort();
        let p95 = times[23];
        println!(
            "{version} newest 100 of 100000 shares, 25 trials: median {:?}, p95 {p95:?}",
            times[12]
        );
        if version == "indexed" {
            assert!(p95.as_millis() < 500, "opening the inbox took {p95:?}");
        }
    }
}

#[test]
fn search_a_live_phone_receipt_and_recover_the_original_after_restart() {
    let dir = tempdir().unwrap();
    let library = Library::open(dir.path()).unwrap();
    assert!(library.search_phone_items("").unwrap().is_empty());
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let output = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .args(["-c", r#"
import io, sys, zipfile
from pathlib import Path
from phone_learning import process_pending, receive_imessage
from saved_items import SavedItems
root=Path(sys.argv[1]); lib=SavedItems(root/'phone-inbox')
p=root/'lecture.pptx'
with zipfile.ZipFile(p,'w') as z:
    z.writestr('ppt/presentation.xml','<presentation/>')
    z.writestr('ppt/slides/slide1.xml','<s xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>Backpropagation</a:t></s>')
msg=dict(service='iMessage',from_number='sender',to_number='recipient',is_outbound=False,message_handle='fixture',media_url='synthetic')
print(receive_imessage(lib,msg,'sender','recipient',lambda url,folder:p))
assert process_pending(lib)==(1,0)
lib.message('another private desktop note','AIML')
"#])
        .arg(dir.path()).current_dir(root).output().unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let id = String::from_utf8(output.stdout).unwrap();
    let db = rusqlite::Connection::open(dir.path().join("phone-inbox/journal.sqlite")).unwrap();
    db.execute(
        "UPDATE source_event SET recorded_at=datetime('2026-12-03 12:00','utc')",
        [],
    )
    .unwrap();
    let yesterday = library.phone_brief("2026-12-03").unwrap();
    assert_eq!(yesterday.len(), 1);
    assert!(yesterday[0].contains("lecture"));
    assert!(library.phone_brief("2026-12-04").unwrap().is_empty());
    let library = Library::open(dir.path()).unwrap();
    for term in ["backpropagation", "training", "AIML", ""] {
        let rows = library.search_phone_items(term).unwrap();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].origins[0].origin, "iMessage");
        assert_eq!(rows[0].id, id.trim());
    }
    let PhoneTarget::File(copy) = library.phone_target(id.trim()).unwrap() else {
        panic!("expected a deck")
    };
    assert_eq!(
        fs::read(&copy).unwrap(),
        fs::read(dir.path().join("lecture.pptx")).unwrap()
    );
    fs::write(&copy, b"viewer edit").unwrap();
    library.phone_target(id.trim()).unwrap();
    assert_eq!(
        fs::read(&copy).unwrap(),
        fs::read(dir.path().join("lecture.pptx")).unwrap()
    );
    assert!(library.phone_target("../lecture.pptx").is_err());
}
