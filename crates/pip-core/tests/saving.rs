use pip_core::capture::png;
use pip_core::Library;

fn picture(shade: u8) -> Vec<u8> {
    png(16, 12, &[shade, 90, 40, 255].repeat(16 * 12))
}

#[test]
fn a_pasted_or_dropped_picture_is_saved_in_one_step() {
    let profile = tempfile::tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    let dropped = library
        .save_image(
            &picture(1),
            "Screenshot 2026-12-07 101500.PNG",
            "Dropped file",
        )
        .unwrap();
    assert_eq!(dropped.filename, "Screenshot 2026-12-07 101500.png");
    assert_eq!(dropped.origin, "Dropped file");
    assert_eq!(library.search("101500").unwrap(), vec![dropped]);
    let pasted = library.save_image(&picture(2), "", "Pasted image").unwrap();
    assert_eq!(pasted.filename, "Pasted image.png");
    let renamed = library
        .save_image(&picture(3), "..\\..\\secrets/hinge.jpeg", "Dropped file")
        .unwrap();
    assert_eq!(renamed.filename, "hinge.png");
    assert!(library
        .save_image(b"GIF89a....", "loop.gif", "Dropped file")
        .is_err());
    assert!(library
        .save_image(&picture(4)[..40], "cut.png", "Dropped file")
        .is_err());
}

#[test]
fn a_note_added_after_saving_is_searchable_and_can_be_cleared() {
    let profile = tempfile::tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    let saved = library
        .save_image(&picture(5), "lamp.png", "Pasted image")
        .unwrap();
    let noted = library
        .annotate(
            saved.capture_id,
            " Desk lamp ",
            " Remember the brass hinge ",
        )
        .unwrap();
    assert_eq!(
        (noted.capture_id, noted.project.as_str()),
        (saved.capture_id, "Desk lamp")
    );
    assert_eq!(noted.reason, "Remember the brass hinge");
    assert_eq!(library.search("brass hinge").unwrap(), vec![noted.clone()]);
    let cleared = library.annotate(saved.capture_id, "", "").unwrap();
    assert!(library.search("brass hinge").unwrap().is_empty());
    assert_eq!(library.search("lamp.png").unwrap(), vec![cleared]);
    assert!(library.annotate(9999, "Lamp", "").is_err());
    assert!(library
        .annotate(saved.capture_id, "", &"x".repeat(2001))
        .is_err());
}

#[test]
fn a_note_that_matches_an_earlier_save_of_the_same_picture_joins_it() {
    let profile = tempfile::tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    let first = library
        .save_image(&picture(6), "hinge.png", "Pasted image")
        .unwrap();
    let first = library.annotate(first.capture_id, "Lamp", "brass").unwrap();
    let again = library
        .save_image(&picture(6), "hinge.png", "Pasted image")
        .unwrap();
    assert_ne!(again.capture_id, first.capture_id);
    assert_eq!(
        library.annotate(again.capture_id, "Lamp", "brass").unwrap(),
        first
    );
    assert_eq!(library.search("").unwrap(), vec![first]);
}
