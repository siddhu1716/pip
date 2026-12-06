use pip_core::Library;
use tempfile::tempdir;

#[test]
fn checkpoint_versions_resume_after_reopen_and_focus_keeps_its_original_deadline() {
    let profile = tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    let saved = library
        .save_checkpoint("v1", "Pip", "Inspect the hinge", 100)
        .unwrap();
    assert_eq!(saved.resumed.unwrap().id, "v1");
    assert_eq!(
        library
            .start_focus("focus-1", "v1", 1, 120)
            .unwrap()
            .focus
            .unwrap()
            .deadline,
        180
    );
    let next = library
        .save_checkpoint("v2", "Pip", "Print the mount", 135)
        .unwrap();
    assert_eq!(next.resumed.unwrap().supersedes_id.as_deref(), Some("v1"));
    assert_eq!(
        next.focus.unwrap().checkpoint.next_step,
        "Inspect the hinge"
    );
    drop(library);
    let library = Library::open(profile.path()).unwrap();
    let loaded = library.work_state(150).unwrap();
    assert_eq!(loaded.checkpoints.len(), 1);
    assert_eq!(loaded.resumed.unwrap().id, "v2");
    let running = loaded.focus.unwrap();
    assert_eq!(
        (running.started_at, running.deadline, running.ended_at),
        (120, 180, None)
    );
    assert_eq!(
        library
            .resume_checkpoint("v1", 155)
            .unwrap()
            .resumed
            .unwrap()
            .id,
        "v1"
    );
    assert!(library.start_focus("competing", "v2", 25, 160).is_err());
    assert_eq!(
        library
            .start_focus("focus-1", "v1", 1, 170)
            .unwrap()
            .focus
            .unwrap()
            .deadline,
        180
    );
    assert_eq!(
        library.work_state(199).unwrap().focus.unwrap().ended_at,
        Some(180)
    );
    assert_eq!(
        library.work_state(165).unwrap().focus.unwrap().ended_at,
        Some(180)
    );
    let newer = library
        .start_focus("focus-2", "v2", 50, 201)
        .unwrap()
        .focus
        .unwrap();
    assert_eq!(newer.checkpoint.id, "v2");
    assert_eq!(
        library.finish_focus("focus-1", 205).unwrap().focus.unwrap(),
        newer
    );
    assert_eq!(
        library
            .finish_focus("focus-2", 220)
            .unwrap()
            .focus
            .unwrap()
            .ended_at,
        Some(220)
    );
    assert_eq!(
        library
            .finish_focus("focus-2", 240)
            .unwrap()
            .focus
            .unwrap()
            .ended_at,
        Some(220)
    );
}

#[test]
fn retries_are_idempotent_and_invalid_requests_leave_existing_work_intact() {
    let profile = tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    assert!(library.save_checkpoint("v1", " ", "step", 100).is_err());
    library.save_checkpoint("v1", "A", "first", 100).unwrap();
    library.save_checkpoint("v2", "A", "second", 200).unwrap();
    library.save_checkpoint("v3", "B", "third", 300).unwrap();
    let state = library.save_checkpoint("v1", "A", "first", 350).unwrap();
    assert_eq!(state.resumed.unwrap().id, "v3");
    assert_eq!(state.checkpoints.len(), 2);
    assert!(library
        .save_checkpoint("v1", "other", "reuse", 400)
        .is_err());
    assert!(library.resume_checkpoint("missing", 401).is_err());
    assert!(library.start_focus("s", "missing", 25, 402).is_err());
    assert!(library.start_focus("s", "v2", 0, 403).is_err());
    assert!(library.start_focus("s", "v2", 181, 404).is_err());
    assert!(library.work_state(405).unwrap().focus.is_none());
}
