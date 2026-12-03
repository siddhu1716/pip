use super::*;
use std::fs;

const PNG: &[u8] = include_bytes!("../icons/32x32.png");

#[test]
fn only_the_selected_screenshot_can_be_saved_and_reopened_by_id() {
    let sandbox = tempfile::tempdir().unwrap();
    let profile = sandbox.path().join("desk");
    let source = sandbox.path().join("prototype.png");
    fs::write(&source, PNG).unwrap();
    let mut desk = Desk::new(&profile).unwrap();

    let selection = desk.picker_result(Some(source.clone())).unwrap().unwrap();
    assert_eq!(selection.filename, "prototype.png");
    assert!(desk
        .save("unknown selection", "Lamp", "brass hinge")
        .is_err());
    assert!(desk.save(&selection.token, "Lamp", "").is_err());
    let saved = desk.save(&selection.token, "Lamp", "brass hinge").unwrap();
    assert!(desk.save(&selection.token, "Lamp", "reuse").is_err());
    drop(desk);

    fs::rename(&source, sandbox.path().join("moved.png")).unwrap();
    let desk = Desk::new(&profile).unwrap();
    let found = desk.search("brass hinge").unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].id, saved.id);
    assert_eq!(found[0].project, "Lamp");
    assert_eq!(found[0].reason, "brass hinge");
    assert!(desk
        .open(source.to_str().unwrap(), |_| panic!("unselected file"))
        .is_err());
    desk.open(&saved.id, |original| {
        assert_eq!(fs::read(original).unwrap(), PNG);
        Ok(())
    })
    .unwrap();
}

#[test]
fn replacing_a_selection_invalidates_its_token_and_cancelling_keeps_the_current_one() {
    let sandbox = tempfile::tempdir().unwrap();
    let mut desk = Desk::new(&sandbox.path().join("desk")).unwrap();
    let file = sandbox.path().join("picked.png");
    fs::write(&file, PNG).unwrap();
    let first = desk.picker_result(Some(file.clone())).unwrap().unwrap();
    let last = desk.picker_result(Some(file)).unwrap().unwrap();
    assert!(desk.picker_result(None).unwrap().is_none());
    assert!(desk.save(&first.token, "Lamp", "stale").is_err());
    assert!(desk.save(&last.token, "Lamp", "final").is_ok());
}
