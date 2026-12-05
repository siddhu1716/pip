use pip_core::{
    migration::phone::{Capture, PhoneInbox, PhoneTarget},
    Library,
};
use rusqlite::Connection;
use sha2::{Digest, Sha256};
use std::{fs, path::Path, process::Command};
use tempfile::tempdir;

const PNG: &[u8] = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR synthetic screenshot";

/// Runs a script with the repository's Python transports, as the Desk's phone tests do.
fn python(script: &str, args: &[&Path]) -> String {
    let output = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .arg("-c")
        .arg(script)
        .args(args)
        .current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."))
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout).unwrap()
}

/// Every table, index and trigger with its SQL, ignoring layout.
fn schema(db: &Path) -> Vec<String> {
    let db = Connection::open(db).unwrap();
    let mut rows = db
        .prepare(
            "SELECT type, name, tbl_name, coalesce(sql, '') FROM sqlite_schema
             WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name",
        )
        .unwrap();
    let rows = rows
        .query_map([], |r| {
            let sql: String = r.get(3)?;
            let mut flat = sql.split_whitespace().collect::<Vec<_>>().join(" ");
            for mark in ["(", ")", ","] {
                flat = flat
                    .replace(&format!(" {mark}"), mark)
                    .replace(&format!("{mark} "), mark);
            }
            Ok(format!(
                "{} {} {} {}",
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                flat
            ))
        })
        .unwrap();
    rows.map(Result::unwrap).collect()
}

const CREATE_PYTHON_LIBRARY: &str = "import sys; from pathlib import Path; \
    from saved_items import SavedItems; SavedItems(Path(sys.argv[1]))";

#[test]
fn the_desk_creates_the_phone_library_that_python_creates() {
    let dir = tempdir().unwrap();
    let desk = dir.path().join("desk");
    PhoneInbox::open(&desk).unwrap();
    let theirs = dir.path().join("python");
    python(CREATE_PYTHON_LIBRARY, &[&theirs]);
    let created = schema(&desk.join("journal.sqlite"));
    for object in [
        "table phone_work",
        "trigger saves_fts_update",
        "index phone_receipt_by_origin",
    ] {
        assert!(
            created.iter().any(|row| row.starts_with(object)),
            "{object} missing"
        );
    }
    assert_eq!(created, schema(&theirs.join("journal.sqlite")));
    // Python's own setup finds nothing to change in a library the Desk created.
    python(CREATE_PYTHON_LIBRARY, &[&desk]);
    assert_eq!(schema(&desk.join("journal.sqlite")), created);
    // Reopening keeps the library as it is.
    PhoneInbox::open(&desk).unwrap();
    assert_eq!(schema(&desk.join("journal.sqlite")), created);
}

/// Text that phones share, including links that the Python transports keep as notes.
const SHARES: &[&str] = &[
    "https://example.org/brass-hinge",
    "Look at this  https://Example.ORG/Path/To?Q=1#Frag. ",
    "https://www.instagram.com/reel/AbC_d-1/?igsh=xyz",
    "https://instagram.com/reels/XyZ",
    "https://WWW.Instagram.com/p/Code/",
    "https://m.instagram.com/tv/Code123/extra",
    "HTTPS://EXAMPLE.org",
    "https://example.org/?",
    "https://EXAMPLE.org:443/Path/",
    "http://[2001:DB8::1]:8080/x",
    "see https://example.org/a;b, and more",
    "https://example.org/x;;..",
    "https://example.org/a b",
    "first caption https://example.org/same",
    "https://example.org/same second caption",
    "https://例え.テスト/パス",
    "https://user@example.org/x",
    "https://exa\\mple.org/x",
    "https://:80/x",
    "https://[::1/x",
    "https://ex.org\u{ff0f}x",
    "a mention of http:// without a host",
    "not a link at all\nsecond line",
    "\u{2028}Unicode line\u{2029}separator text\u{3000}",
    "x\u{1c}y",
    "Ünïcödé note with emoji 🙂 ",
    "A note whose first line is longer than the seventy-two characters that a title keeps",
];

#[test]
fn shared_links_and_notes_get_the_ids_python_gives_them() {
    let dir = tempdir().unwrap();
    let desk = dir.path().join("desk");
    let inbox = PhoneInbox::open(&desk).unwrap();
    for text in SHARES {
        inbox.save(Capture::Text(text), "", "Phone app").unwrap();
    }
    let shares = dir.path().join("shares.json");
    fs::write(&shares, serde_json::to_vec(SHARES).unwrap()).unwrap();
    let report = python(
        r#"
import json, sqlite3, sys
from pathlib import Path
from memory_archive import validate
from saved_items import SavedItems
desk, home, shares = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
lib = SavedItems(home)
for text in shares:
    lib.message(text, "AIML", origin="Phone app")
checked = SavedItems(desk)
with checked.connection() as db:
    for row in db.execute("SELECT * FROM saves"):
        validate(checked, dict(row))
def rows(folder):
    with sqlite3.connect(folder / "journal.sqlite") as db:
        return sorted(db.execute("SELECT id,kind,source,title,note,project FROM saves").fetchall())
print(json.dumps({"desk": rows(desk), "python": rows(home)}))
"#,
        &[&desk, &dir.path().join("python"), &shares],
    );
    let report: serde_json::Value = serde_json::from_str(&report).unwrap();
    assert_eq!(report["desk"], report["python"]);
    assert_eq!(report["desk"].as_array().unwrap().len(), SHARES.len() - 1);
    let too_long = "a".repeat(65537);
    assert!(inbox
        .save(Capture::Text(&too_long), "", "Phone app")
        .is_err());
    assert!(inbox.save(Capture::Text(" \n "), "", "Phone app").is_err());
}

#[test]
fn a_resent_phone_capture_keeps_one_save_and_its_original() {
    let dir = tempdir().unwrap();
    let root = dir.path().join("phone-inbox");
    let inbox = PhoneInbox::open(&root).unwrap();
    let id = format!("{:x}", Sha256::digest(PNG));
    let screenshot = Capture::Media {
        bytes: PNG,
        extension: ".png",
    };
    let first = inbox.save(screenshot, "for my desk", "Phone app").unwrap();
    assert_eq!((first.id.as_str(), first.kind), (id.as_str(), "Image"));
    inbox
        .save(screenshot, "for my desk\nand the hinge", "Phone app")
        .unwrap();
    inbox.save(screenshot, "", "Phone app").unwrap();
    let clip: Vec<u8> = [&b"\0\0\0\x18ftypmp42"[..], &[0; 64]].concat();
    let video = inbox
        .save(
            Capture::Media {
                bytes: &clip,
                extension: ".mov",
            },
            "",
            "Phone app",
        )
        .unwrap();
    assert_eq!(video.kind, "Video");
    for (bytes, extension) in [
        (&b"not a picture"[..], ".png"),
        (&b"GIF89a"[..], ".jpg"),
        (&b"\0\0\0\x18moov"[..], ".mp4"),
        (&b""[..], ".png"),
    ] {
        let refused = inbox.save(Capture::Media { bytes, extension }, "", "Phone app");
        assert!(refused.is_err(), "{extension} accepted {bytes:?}");
    }

    let db = Connection::open(root.join("journal.sqlite")).unwrap();
    let row: (String, String, String, String, String) = db
        .query_row(
            "SELECT kind, source, title, note, project FROM saves WHERE id=?1",
            [&id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?)),
        )
        .unwrap();
    assert_eq!(
        row,
        (
            "Image".into(),
            format!("{id}.png"),
            "Phone capture.png".into(),
            "for my desk\nand the hinge".into(),
            "AIML".into()
        )
    );
    let counts: (i64, i64, i64) = db
        .query_row(
            "SELECT (SELECT count(*) FROM saves),
                (SELECT count(*) FROM source_event WHERE origin='Phone app'),
                (SELECT count(*) FROM phone_work WHERE done=0)",
            [],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        )
        .unwrap();
    assert_eq!(counts, (2, 2, 2));
    assert_eq!(
        fs::read(root.join("saved-media").join(format!("{id}.png"))).unwrap(),
        PNG
    );
    python(
        r#"
import sys
from pathlib import Path
from memory_archive import validate
from saved_items import SavedItems
lib = SavedItems(Path(sys.argv[1]))
with lib.connection() as db:
    for row in db.execute("SELECT * FROM saves"):
        validate(lib, dict(row))
"#,
        &[&root],
    );
}

#[test]
fn text_read_from_a_phone_screenshot_becomes_searchable() {
    let dir = tempdir().unwrap();
    let inbox = PhoneInbox::open(&dir.path().join("phone-inbox")).unwrap();
    let saved = inbox
        .save(
            Capture::Media {
                bytes: PNG,
                extension: ".png",
            },
            "",
            "Phone app",
        )
        .unwrap();
    let waiting = inbox.images_without_text(10).unwrap();
    assert_eq!(waiting.len(), 1);
    assert_eq!(waiting[0].0, saved.id);
    assert_eq!(fs::read(&waiting[0].1).unwrap(), PNG);
    assert!(inbox.search("torch", 4).unwrap().is_empty());
    assert!(
        inbox.learning_due().unwrap(),
        "a new capture waits for a topic"
    );

    let text = "ModuleNotFoundError: No module named torch";
    assert!(inbox.set_text(&saved.id, text).unwrap());
    assert!(!inbox.set_text(&saved.id, "later reading").unwrap());
    assert!(inbox.images_without_text(10).unwrap().is_empty());
    let found = inbox.search("torch module", 4).unwrap();
    assert_eq!(found.len(), 1);
    let described = inbox.describe(&found[0], 400);
    assert!(
        described.contains("Text read from image: ModuleNotFoundError"),
        "{described}"
    );
    assert!(
        !described.contains(&dir.path().display().to_string()),
        "{described}"
    );
    // The Desk's phone inbox finds the same save.
    let library = Library::open(dir.path()).unwrap();
    assert_eq!(library.search_phone_items("torch").unwrap().len(), 1);
    let db = inbox.connection().unwrap();
    db.execute("UPDATE phone_work SET done=1", []).unwrap();
    assert!(!inbox.learning_due().unwrap());
}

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
