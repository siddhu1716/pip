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