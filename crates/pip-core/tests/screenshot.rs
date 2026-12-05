use pip_core::Library;
use std::fs;
use tempfile::tempdir;

// A one-pixel PNG used as a deliberately selected screenshot.
const PNG: &[u8] = include_bytes!("fixtures/screenshot.png");
const JPEG: &[u8] = include_bytes!("fixtures/screenshot.jpg");
const PNG_ID: &str = "d129917b3cb8fb811dce37807e4f5e7ae6a23a0705313ac3e045557beb029f41";

#[test]
fn find_and_open_the_original_after_restarting_offline_and_moving_the_source() {
    let sandbox = tempdir().unwrap();
    let profile = sandbox.path().join("profile");
    let source = sandbox.path().join("desk-capture.png");
    fs::write(&source, PNG).unwrap();

    let saved = {
        let library = Library::open(&profile).unwrap();
        library
            .save_screenshot(&source, "Desk lamp", "remember the brass hinge")
            .unwrap()
    };
    fs::rename(&source, sandbox.path().join("moved.png")).unwrap();

    let library = Library::open(&profile).unwrap();
    let results = library.search("brass hinge").unwrap();
    assert_eq!(results.len(), 1);
    let recovered = &results[0];
    assert_eq!(recovered.id, saved.id);
    assert_eq!(recovered.id, PNG_ID);
    assert_eq!(recovered.filename, "desk-capture.png");
    assert_eq!(recovered.project, "Desk lamp");
    assert_eq!(recovered.reason, "remember the brass hinge");
    assert_eq!(recovered.origin, "Desktop file picker");
    assert!(recovered.created_at > 0);
    assert_eq!(recovered.created_at, saved.created_at);
    assert_eq!(
        fs::read(library.original(&recovered.id).unwrap()).unwrap(),
        PNG
    );
}

#[test]
fn repeated_saves_share_the_bytes_and_preserve_each_projects_reason() {
    let sandbox = tempdir().unwrap();
    let profile = sandbox.path().join("profile");
    let selected = sandbox.path().join("capture.png");
    fs::write(&selected, PNG).unwrap();
    let library = Library::open(&profile).unwrap();
    let callers = std::sync::Barrier::new(4);
    let captures = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..4)
            .map(|_| {
                scope.spawn(|| {
                    callers.wait();
                    library
                        .save_screenshot(&selected, "Cart", "keep the wheel detail")
                        .unwrap()
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().unwrap())
            .collect::<Vec<_>>()
    });
    assert!(captures
        .iter()
        .all(|item| item.capture_id == captures[0].capture_id));
    let other = library
        .save_screenshot(&selected, "Café", "compare the labelled 5% notch")
        .unwrap();
    assert_eq!(other.id, PNG_ID);
    assert_ne!(other.capture_id, captures[0].capture_id);
    assert_eq!(library.search("").unwrap().len(), 2);
    assert_eq!(library.search("CAFÉ").unwrap(), vec![other.clone()]);
    assert_eq!(library.search("5%").unwrap(), vec![other]);
    assert!(library.search("5_").unwrap().is_empty());
    let db = rusqlite::Connection::open(profile.join("screenshot-library.sqlite3")).unwrap();
    assert_eq!(
        db.query_row("SELECT count(*) FROM originals", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        1
    );
}

#[test]
fn only_complete_supported_images_and_deliberate_metadata_are_saved() {
    let sandbox = tempdir().unwrap();
    let library = Library::open(&sandbox.path().join("profile")).unwrap();
    let source = sandbox.path().join("capture.png");
    for invalid in [
        &b"not a picture"[..],
        &PNG[..37],
        &JPEG[..32],
        &PNG[..PNG.len() - 1],
        &JPEG[..JPEG.len() - 1],
    ] {
        fs::write(&source, invalid).unwrap();
        assert!(library.save_screenshot(&source, "Desk", "reason").is_err());
    }
    assert!(library.search("").unwrap().is_empty());
    fs::write(&source, JPEG).unwrap();
    let saved = library
        .save_screenshot(&source, "Desk", "JPEG from a camera")
        .unwrap();
    let original = library.original(&saved.id).unwrap();
    assert_eq!(original.extension().unwrap(), "jpg");
    assert_eq!(fs::read(&original).unwrap(), JPEG);
    fs::write(&original, b"edited viewer copy").unwrap();
    assert_eq!(
        fs::read(library.original(&saved.id).unwrap()).unwrap(),
        JPEG
    );
    assert!(library.original("../other-project").is_err());
    assert!(library.original(&"0".repeat(64)).is_err());
}

#[test]
fn a_screenshot_saves_without_a_project_or_note_and_is_found_by_its_file_name() {
    let sandbox = tempdir().unwrap();
    let library = Library::open(&sandbox.path().join("profile")).unwrap();
    let source = sandbox.path().join("import-error.png");
    fs::write(&source, PNG).unwrap();
    let saved = library.save_screenshot(&source, "  ", "\n").unwrap();
    assert_eq!((saved.project.as_str(), saved.reason.as_str()), ("", ""));
    assert_eq!(library.search("import-error").unwrap(), vec![saved.clone()]);
    assert_eq!(
        library.save_screenshot(&source, "", "").unwrap().capture_id,
        saved.capture_id
    );
    assert_eq!(library.search("").unwrap().len(), 1);
}

#[test]
fn words_read_from_a_screenshot_find_every_save_of_it() {
    let sandbox = tempdir().unwrap();
    let library = Library::open(&sandbox.path().join("profile")).unwrap();
    let source = sandbox.path().join("capture.png");
    fs::write(&source, PNG).unwrap();
    let plain = library.save_screenshot(&source, "", "").unwrap();
    let noted = library
        .save_screenshot(&source, "Pip", "fix later")
        .unwrap();
    assert_eq!(
        library.originals_without_text(10).unwrap(),
        vec![PNG_ID.to_owned()]
    );
    library
        .set_text(PNG_ID, "ModuleNotFoundError: No module named 'Requests'")
        .unwrap();
    assert!(library.originals_without_text(10).unwrap().is_empty());
    let found = library.search("requests modulenotfounderror").unwrap();
    assert_eq!(found.len(), 2);
    assert!(found.contains(&plain) && found.contains(&noted));
    // Words can come from the note and from the image.
    assert_eq!(library.search("requests later").unwrap(), vec![noted]);
}

#[test]
fn oversized_inputs_are_rejected_before_storage() {
    let sandbox = tempdir().unwrap();
    let library = Library::open(&sandbox.path().join("profile")).unwrap();
    let source = sandbox.path().join("wide.png");
    fs::write(&source, include_bytes!("fixtures/wide.png")).unwrap();
    let err = library
        .save_screenshot(&source, "Desk", "wide")
        .unwrap_err();
    assert!(err.to_string().contains("too large"));
    fs::File::create(&source)
        .unwrap()
        .set_len(64 * 1024 * 1024 + 1)
        .unwrap();
    let err = library
        .save_screenshot(&source, "Desk", "large file")
        .unwrap_err();
    assert!(err.to_string().contains("64 MiB"));
    assert!(library.search("").unwrap().is_empty());
}

#[test]
fn interrupted_save_rolls_back_the_original_and_retry_succeeds() {
    let sandbox = tempdir().unwrap();
    let profile = sandbox.path().join("profile");
    let source = sandbox.path().join("lamp.png");
    fs::write(&source, PNG).unwrap();
    let library = Library::open(&profile).unwrap();
    let db = rusqlite::Connection::open(profile.join("screenshot-library.sqlite3")).unwrap();
    db.execute_batch(
        "CREATE TRIGGER simulate_error BEFORE INSERT ON captures
                      BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END;",
    )
    .unwrap();
    assert!(library
        .save_screenshot(&source, "Desk", "lampshade")
        .is_err());
    assert!(library.search("").unwrap().is_empty());
    assert!(library.original(PNG_ID).is_err());

    db.execute_batch("DROP TRIGGER simulate_error").unwrap();
    let saved = library
        .save_screenshot(&source, "Desk", "lampshade")
        .unwrap();
    assert_eq!(fs::read(library.original(&saved.id).unwrap()).unwrap(), PNG);
}

#[test]
fn a_save_is_found_by_its_words_in_any_order() {
    let sandbox = tempdir().unwrap();
    let source = sandbox.path().join("trace.png");
    fs::write(&source, PNG).unwrap();
    let library = Library::open(&sandbox.path().join("profile")).unwrap();
    let saved = library
        .save_screenshot(
            &source,
            "Pip",
            "Python ModuleNotFoundError when importing torch",
        )
        .unwrap();
    for query in [
        "torch python",
        "that python import error?",
        "IMPORTING Torch.",
    ] {
        assert_eq!(
            library.search(query).unwrap(),
            vec![saved.clone()],
            "{query}"
        );
    }
    assert!(library.search("python import rust").unwrap().is_empty());
}

#[test]
fn starting_the_screenshot_library_leaves_both_legacy_formats_untouched() {
    let profile = tempdir().unwrap();
    let paths = ["journal.sqlite", "library.sqlite3"].map(|name| profile.path().join(name));
    for db_path in &paths {
        let db = rusqlite::Connection::open(db_path).unwrap();
        db.execute_batch(
            "CREATE TABLE saves(id INTEGER PRIMARY KEY, body TEXT);
                          INSERT INTO saves(body) VALUES ('legacy user data');",
        )
        .unwrap();
    }
    let before = paths.each_ref().map(|p| fs::read(p).unwrap());
    let library = Library::open(profile.path()).unwrap();
    assert!(library.search("").unwrap().is_empty());
    assert_eq!(before, paths.each_ref().map(|p| fs::read(p).unwrap()));
}

#[cfg(unix)]
#[test]
fn a_link_cannot_redirect_the_viewer_or_the_managed_directory() {
    use std::os::unix::fs::symlink;
    let sandbox = tempdir().unwrap();
    let profile = sandbox.path().join("profile");
    let library = Library::open(&profile).unwrap();
    let source = sandbox.path().join("input.png");
    fs::write(&source, PNG).unwrap();
    let item = library
        .save_screenshot(&source, "Desk", "lamp reference")
        .unwrap();
    let outside = sandbox.path().join("outside");
    fs::create_dir(&outside).unwrap();
    symlink(&outside, profile.join("originals")).unwrap();
    assert!(library.original(&item.id).is_err());
    assert_eq!(fs::read_dir(&outside).unwrap().count(), 0);

    fs::remove_file(profile.join("originals")).unwrap();
    let original = library.original(&item.id).unwrap();
    fs::remove_file(&original).unwrap();
    symlink(&source, &original).unwrap();
    assert!(library.original(&item.id).is_err());
    assert_eq!(fs::read(source).unwrap(), PNG);
}
