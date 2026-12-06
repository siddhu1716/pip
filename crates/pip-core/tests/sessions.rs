use pip_core::sessions::{Index, Observation, Source, Status};
use tempfile::tempdir;

fn observation(source: Source, id: &str, status: Status, at: i64) -> Observation {
    Observation {
        source,
        id: id.into(),
        project: "C:/work/Pip".into(),
        title: "Pip".into(),
        status,
        at,
        editor_scheme: None,
        also_seen_in: None,
    }
}

#[test]
fn opt_in_cache_survives_restart_and_deduplicates_copilot_surfaces() {
    let home = tempdir().unwrap();
    let index = Index::open(home.path()).unwrap();
    let id = "aba214c1-f9c2-4c8f-bdea-f48a4316f601";
    let cli = Source::Copilot;
    let ide = Source::VsCode;
    assert!(index
        .replace(cli, &[observation(cli, id, Status::Working, 12)])
        .is_err());
    index.enable(cli, true).unwrap();
    index.enable(ide, true).unwrap();
    index
        .replace(cli, &[observation(cli, id, Status::NeedsInput, 16)])
        .unwrap();
    index
        .replace(ide, &[observation(ide, id, Status::TurnFinished, 15)])
        .unwrap();
    let index = Index::open(home.path()).unwrap();
    let rows = index.rows().unwrap();
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0].status, Status::NeedsInput);
    assert_eq!(rows[0].also_seen_in, Some(ide));
    assert_eq!(index.source_row(ide, id).unwrap().unwrap().source, ide);
    index
        .replace(ide, &[observation(ide, id, Status::Unknown, 32)])
        .unwrap();
    assert_eq!(index.rows().unwrap()[0].status, Status::NeedsInput);
    index
        .replace(cli, &[observation(cli, id, Status::Unknown, 30)])
        .unwrap();
    assert_eq!(index.rows().unwrap()[0].at, 16);
    index.enable(cli, false).unwrap();
    assert!(index.source_row(cli, id).unwrap().is_none());
    assert_eq!(index.rows().unwrap()[0].also_seen_in, None);
    assert_eq!(index.rows().unwrap()[0].status, Status::TurnFinished);
    index.enable(ide, false).unwrap();
    assert!(index.rows().unwrap().is_empty());
}

#[test]
fn newer_unknown_activity_updates_its_age_and_preserves_a_verified_peer() {
    let home = tempdir().unwrap();
    let index = Index::open(home.path()).unwrap();
    let (cli, editor) = (Source::Copilot, Source::VsCode);
    for source in [cli, editor] {
        index.enable(source, true).unwrap();
    }
    for at in [12, 35] {
        index
            .replace(editor, &[observation(editor, "id", Status::Unknown, at)])
            .unwrap();
        assert_eq!(index.rows().unwrap()[0].at, at);
    }
    index
        .replace(cli, &[observation(cli, "id", Status::NeedsInput, 24)])
        .unwrap();
    let latest = &index.rows().unwrap()[0];
    assert_eq!(
        (latest.source, latest.status, latest.at),
        (cli, Status::NeedsInput, 24)
    );
}

#[test]
fn existing_index_upgrades_and_remembers_an_external_editor_address() {
    let home = tempdir().unwrap();
    let db = rusqlite::Connection::open(home.path().join("coding-sessions.sqlite3")).unwrap();
    db.execute_batch("CREATE TABLE observations(source TEXT NOT NULL, id TEXT NOT NULL, project TEXT NOT NULL, title TEXT NOT NULL, status INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(source,id));").unwrap();
    drop(db);
    let index = Index::open(home.path()).unwrap();
    index.enable(Source::VsCode, true).unwrap();
    let mut row = observation(Source::VsCode, "id", Status::TurnFinished, 10);
    row.editor_scheme = Some("copilotcli".into());
    index
        .replace(Source::VsCode, std::slice::from_ref(&row))
        .unwrap();
    assert_eq!(
        Index::open(home.path()).unwrap().rows().unwrap()[0]
            .editor_scheme
            .as_deref(),
        Some("copilotcli")
    );
    row.editor_scheme = Some("file".into());
    assert!(index.replace(Source::VsCode, &[row]).is_err());
}

#[test]
fn cached_two_hundred_sessions_stay_below_half_a_second() {
    let home = tempdir().unwrap();
    let index = Index::open(home.path()).unwrap();
    index.enable(Source::Claude, true).unwrap();
    let rows: Vec<_> = (0..200)
        .map(|n| {
            observation(
                Source::Claude,
                &format!("00000000-0000-4000-8000-{n:012}"),
                Status::TurnFinished,
                n,
            )
        })
        .collect();
    index.replace(Source::Claude, &rows).unwrap();
    let mut times = Vec::new();
    for _ in 0..50 {
        let start = std::time::Instant::now();
        assert_eq!(index.rows().unwrap().len(), 200);
        times.push(start.elapsed());
    }
    times.sort();
    println!("200 cached sessions, 50 reads, p95 {:?}", times[47]);
    assert!(times[47] < std::time::Duration::from_millis(500));
}

#[test]
fn a_session_unheard_from_for_half_an_hour_is_no_longer_called_working() {
    let home = tempdir().unwrap();
    let index = Index::open(home.path()).unwrap();
    index.enable(Source::Claude, true).unwrap();
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap()
        .as_secs() as i64;
    let (fresh, quiet, waiting) = (
        "00000000-0000-4000-8000-000000000001",
        "00000000-0000-4000-8000-000000000002",
        "00000000-0000-4000-8000-000000000003",
    );
    index
        .replace(
            Source::Claude,
            &[
                observation(Source::Claude, fresh, Status::Working, now - 60),
                observation(Source::Claude, quiet, Status::Working, now - 31 * 60),
                observation(Source::Claude, waiting, Status::NeedsInput, now - 3 * 3600),
            ],
        )
        .unwrap();
    let row = |id: &str| {
        index
            .rows()
            .unwrap()
            .into_iter()
            .find(|r| r.id == id)
            .unwrap()
    };
    assert_eq!(row(fresh).status, Status::Working);
    // Pip no longer claims activity it hasn't seen. The age stays, so the Desk says when it last heard.
    assert_eq!((row(quiet).status, row(quiet).at), (Status::Unknown, now - 31 * 60));
    // A question or permission prompt keeps waiting for the person, however long ago it was asked.
    assert_eq!(row(waiting).status, Status::NeedsInput);
}
/// Records a request the way Pip's Claude Code hook does.
fn ask(home: &std::path::Path, id: &str, session: &str, detail: &str, expires: i64) {
    let db = rusqlite::Connection::open(home.join("coding-sessions.sqlite3")).unwrap();
    db.execute(
        "INSERT INTO approvals(id,session,project,tool,detail,risk,asked,expires) VALUES(?,?,'pip','Bash',?,'high',?,?)",
        rusqlite::params![id, session, detail, expires - 90, expires],
    )
    .unwrap();
}

#[test]
fn a_phone_answers_a_waiting_claude_request_once() {
    let home = tempdir().unwrap();
    let index = Index::open(home.path()).unwrap();
    let now = 1_767_225_600;
    let session = "00000000-0000-4000-8000-000000000001";
    // Off until the person turns it on, and only with Claude Code's live status, whose events
    // withdraw a request the session no longer needs.
    assert!(index.waiting(now).unwrap().is_none());
    index.enable(Source::Claude, true).unwrap();
    index.set_approvals(true).unwrap();
    assert!(!index.approvals_on().unwrap());
    index.set_hook(Source::Claude, true).unwrap();
    index.set_approvals(true).unwrap();
    assert!(index.approvals_on().unwrap());

    assert!(index.waiting(now).unwrap().unwrap().is_empty());
    let db = rusqlite::Connection::open(home.path().join("coding-sessions.sqlite3")).unwrap();
    let watched = || db.query_row("SELECT at FROM phone_watch", [], |r| r.get::<_, i64>(0)).unwrap();
    assert_eq!(watched(), now, "The hook waits only while a phone is watching.");

    index
        .replace(Source::Claude, &[observation(Source::Claude, session, Status::NeedsInput, now)])
        .unwrap();
    ask(home.path(), "first", session, "cargo test -p pip-link", now + 90);
    ask(home.path(), "stale", session, "cargo build", now - 1);
    let waiting = index.waiting(now + 5).unwrap().unwrap();
    assert_eq!(watched(), now + 5);
    assert_eq!(waiting.len(), 1, "An expired request is no longer shown.");
    let first = &waiting[0];
    assert_eq!(
        (first.id.as_str(), first.project.as_str(), first.title.as_str(), first.tool.as_str()),
        ("first", "pip", "Pip", "Bash")
    );
    assert_eq!((first.detail.as_str(), first.risk.as_str(), first.expires), ("cargo test -p pip-link", "high", now + 90));

    assert!(index.answer("first", true, now + 6).unwrap());
    assert!(!index.answer("first", false, now + 7).unwrap(), "The first answer wins.");
    assert!(!index.answer("stale", true, now + 7).unwrap());
    assert!(!index.answer("missing", true, now + 7).unwrap());
    let decision: String = db
        .query_row("SELECT decision FROM approvals WHERE id='first'", [], |r| r.get(0))
        .unwrap();
    assert_eq!(decision, "allow");
    assert!(index.waiting(now + 8).unwrap().unwrap().is_empty());

    // Turning the option off clears every waiting request and its detail.
    ask(home.path(), "second", session, "rm -rf target-fixture", now + 90);
    index.set_approvals(false).unwrap();
    assert!(index.waiting(now + 9).unwrap().is_none());
    let left: i64 = db.query_row("SELECT COUNT(*) FROM approvals", [], |r| r.get(0)).unwrap();
    assert_eq!(left, 0);
    drop(db);
    let bytes = std::fs::read(home.path().join("coding-sessions.sqlite3")).unwrap();
    assert!(!bytes.windows(18).any(|w| w == b"rm -rf target-fixt"), "A cleared request left its command on disk.");

    // Turning off Claude Code's live status, or Claude Code itself, also turns the option off.
    index.set_approvals(true).unwrap();
    index.set_hook(Source::Claude, false).unwrap();
    assert!(!index.approvals_on().unwrap());
    index.set_hook(Source::Claude, true).unwrap();
    index.set_approvals(true).unwrap();
    index.enable(Source::Claude, false).unwrap();
    assert!(!index.approvals_on().unwrap());
}