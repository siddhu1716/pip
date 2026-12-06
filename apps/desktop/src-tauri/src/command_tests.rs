use super::*;
use std::fs;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::async_runtime::block_on;

const PNG: &[u8] = include_bytes!("../icons/32x32.png");

#[test]
fn only_the_selected_screenshot_can_be_saved_and_reopened_by_id() {
    let sandbox = tempfile::tempdir().unwrap();
    let profile = sandbox.path().join("desk");
    let source = sandbox.path().join("prototype.png");
    fs::write(&source, PNG).unwrap();
    let desk = Mutex::new(Desk::new(&profile).unwrap());

    let selection = desk
        .lock()
        .unwrap()
        .picker_result(Some(source.clone()))
        .unwrap()
        .unwrap();
    assert_eq!(selection.filename, "prototype.png");
    assert!(block_on(save(&desk, "unknown selection", "Lamp", "brass hinge")).is_err());
    let saved = block_on(save(&desk, &selection.token, "Lamp", "brass hinge")).unwrap();
    assert!(block_on(save(&desk, &selection.token, "Lamp", "reuse")).is_err());
    drop(desk);

    fs::rename(&source, sandbox.path().join("moved.png")).unwrap();
    let desk = Mutex::new(Desk::new(&profile).unwrap());
    let found = block_on(with_library(&desk, |library| library.search("brass hinge"))).unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].id, saved.id);
    assert_eq!(found[0].project, "Lamp");
    assert_eq!(found[0].reason, "brass hinge");
    let opened = Arc::new(AtomicBool::new(false));
    let viewer = Arc::clone(&opened);
    assert!(block_on(open(&desk, source.to_str().unwrap(), move |_| {
        viewer.store(true, Ordering::SeqCst);
        Ok(())
    }))
    .is_err());
    assert!(
        !opened.load(Ordering::SeqCst),
        "unselected file reached the viewer"
    );
    block_on(open(&desk, &saved.id, |original| {
        assert_eq!(fs::read(original).unwrap(), PNG);
        Ok(())
    }))
    .unwrap();
}

#[cfg(windows)]
#[test]
fn a_screenshot_saved_without_a_note_is_found_by_the_words_in_it() {
    let sandbox = tempfile::tempdir().unwrap();
    let source = sandbox.path().join("Screenshot 2026-12-05 101530.png");
    fs::write(
        &source,
        include_bytes!("../tests/fixtures/import-error.png"),
    )
    .unwrap();
    let desk = Mutex::new(Desk::new(&sandbox.path().join("desk")).unwrap());
    let selection = desk
        .lock()
        .unwrap()
        .picker_result(Some(source))
        .unwrap()
        .unwrap();
    let saved = block_on(save(&desk, &selection.token, "", "")).unwrap();
    let library = Arc::clone(&desk.lock().unwrap().library);
    if let Err(unavailable) = pip_platform::screenshot_text(&[]) {
        eprintln!("Skipping: {unavailable}");
        return;
    }
    assert_eq!(read_saved_text(&library, pip_platform::screenshot_text), 1);
    let found = library.search("python import requests error").unwrap();
    assert_eq!(found, vec![saved]);
    assert_eq!(read_saved_text(&library, pip_platform::screenshot_text), 0);
}

#[test]
fn replacing_a_selection_invalidates_its_token_and_cancelling_keeps_the_current_one() {
    let sandbox = tempfile::tempdir().unwrap();
    let desk = Mutex::new(Desk::new(&sandbox.path().join("desk")).unwrap());
    let file = sandbox.path().join("picked.png");
    fs::write(&file, PNG).unwrap();
    let (first, last) = {
        let mut picker = desk.lock().unwrap();
        let first = picker.picker_result(Some(file.clone())).unwrap().unwrap();
        let last = picker.picker_result(Some(file)).unwrap().unwrap();
        assert!(picker.picker_result(None).unwrap().is_none());
        (first, last)
    };
    assert!(block_on(save(&desk, &first.token, "Lamp", "stale")).is_err());
    assert!(block_on(save(&desk, &last.token, "Lamp", "final")).is_ok());
}

#[test]
fn another_command_can_use_the_desk_while_the_viewer_opens_a_screenshot() {
    let sandbox = tempfile::tempdir().unwrap();
    let source = sandbox.path().join("prototype.png");
    fs::write(&source, PNG).unwrap();
    let desk = Arc::new(Mutex::new(Desk::new(&sandbox.path().join("desk")).unwrap()));
    let token = desk
        .lock()
        .unwrap()
        .picker_result(Some(source))
        .unwrap()
        .unwrap()
        .token;
    let saved = block_on(save(&desk, &token, "Lamp", "brass hinge")).unwrap();
    let state = Arc::clone(&desk);
    block_on(open(&desk, &saved.id, move |_| {
        state
            .try_lock()
            .map(drop)
            .map_err(|_| "The Desk stayed locked while the viewer started.".to_owned())
    }))
    .unwrap();
}

#[test]
fn a_pasted_name_is_decoded_from_its_header_and_bad_escapes_stay_literal() {
    assert_eq!(
        percent_decoded("Screenshot%202026-12-07%20%E2%80%94%20lamp.png"),
        "Screenshot 2026-12-07 — lamp.png"
    );
    assert_eq!(percent_decoded("100%25 sure %zz %4"), "100% sure %zz %4");
}
