use pip_core::Library;
use std::fs;
use tempfile::tempdir;

// A one-pixel PNG used as a deliberately selected screenshot.
const PNG: &[u8] = include_bytes!("fixtures/screenshot.png");

#[test]
fn find_and_open_the_original_after_restarting_offline_and_moving_the_source() {
    let sandbox = tempdir().unwrap();
    let profile = sandbox.path().join("profile");
    let source = sandbox.path().join("desk-capture.png");
    fs::write(&source, PNG).unwrap();

    let saved = {
        let library = Library::open(&profile).unwrap();
        library.save_screenshot(&source, "Desk lamp", "remember the brass hinge").unwrap()
    };
    fs::rename(&source, sandbox.path().join("moved.png")).unwrap();

    let library = Library::open(&profile).unwrap();
    let results = library.search("brass hinge").unwrap();
    assert_eq!(results.len(), 1);
    let recovered = &results[0];
    assert_eq!(recovered.id, saved.id);
    assert_eq!(recovered.filename, "desk-capture.png");
    assert_eq!(recovered.project, "Desk lamp");
    assert_eq!(recovered.reason, "remember the brass hinge");
    assert_eq!(recovered.origin, "Desktop file picker");
    assert!(recovered.created_at > 0);
    assert_eq!(recovered.created_at, saved.created_at);
    assert_eq!(fs::read(library.original(&recovered.id).unwrap()).unwrap(), PNG);
}
