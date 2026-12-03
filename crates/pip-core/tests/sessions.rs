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
    index
        .replace(ide, &[observation(ide, id, Status::Unknown, 32)])
        .unwrap();
    assert_eq!(index.rows().unwrap()[0].status, Status::NeedsInput);
    index
        .replace(cli, &[observation(cli, id, Status::Unknown, 30)])
        .unwrap();
    assert_eq!(index.rows().unwrap()[0].at, 16);
    index.enable(cli, false).unwrap();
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
