use pip_core::Library;
use std::fs;
use tempfile::tempdir;

#[test]
fn a_day_persists_and_habits_reset_by_local_date() {
    let root = tempdir().unwrap();
    let lib = Library::open(root.path()).unwrap();
    lib.add_day_item("first", "reminder", "Call Maya", Some(500))
        .unwrap();
    lib.add_day_item("first", "reminder", "Call Maya", Some(500))
        .unwrap();
    assert!(lib
        .add_day_item("first", "note", "different", None)
        .is_err());
    lib.add_day_item("daily", "habit", "Walk", None).unwrap();
    let reopened = Library::open(root.path()).unwrap();
    assert_eq!(reopened.day_items("2026-12-05").unwrap().len(), 2);
    reopened
        .check_day_item("daily", "2026-12-05", true)
        .unwrap();
    let checked = |day| {
        reopened
            .day_items(day)
            .unwrap()
            .into_iter()
            .find(|r| r.id == "daily")
            .unwrap()
            .done
    };
    assert!(checked("2026-12-05"));
    assert!(!checked("2026-12-06"));
    reopened.remove_day_item("first").unwrap();
    assert_eq!(reopened.day_items("2026-12-06").unwrap().len(), 1);
}

#[test]
fn indexed_folder_can_be_refreshed_forgotten_and_revealed_by_id() {
    let root = tempdir().unwrap();
    let folder = tempdir().unwrap();
    let lib = Library::open(root.path()).unwrap();
    fs::write(folder.path().join("Lecture.pptx"), b"deck").unwrap();
    let catalog = lib.add_search_folder(folder.path()).unwrap();
    let found = lib.find_files("lecture", false).unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(
        lib.locate_file(found[0].id).unwrap(),
        folder.path().join("Lecture.pptx").canonicalize().unwrap()
    );
    assert!(lib.find_files("lecture", true).unwrap().is_empty());
    fs::remove_file(folder.path().join("Lecture.pptx")).unwrap();
    lib.refresh_search_folder(catalog.id).unwrap();
    assert!(lib.find_files("lecture", false).unwrap().is_empty());
    lib.forget_search_folder(catalog.id).unwrap();
    assert!(lib.search_folders().unwrap().is_empty());
}

#[test]
fn photo_captions_are_searchable_and_expire_when_the_original_changes() {
    let profile = tempdir().unwrap();
    let folder = tempdir().unwrap();
    let file = folder.path().join("holiday.png");
    image::RgbImage::new(32, 24).save(&file).unwrap();
    let lib = Library::open(profile.path()).unwrap();
    let root = lib.add_search_folder(folder.path()).unwrap();
    let photo = lib.photos_to_read(root.id, 0).unwrap().pop().unwrap();
    assert!(image::load_from_memory(&photo.preview().unwrap()).is_ok());
    lib.save_caption(&photo, "A dog sitting by a tree.")
        .unwrap();
    assert_eq!(lib.find_files("dog", true).unwrap().len(), 1);
    image::RgbImage::new(96, 64).save(&file).unwrap();
    assert!(lib.save_caption(&photo, "outdated").is_err());
    lib.refresh_search_folder(root.id).unwrap();
    assert!(lib.find_files("dog", true).unwrap().is_empty());
    lib.forget_search_folder(root.id).unwrap();
    assert!(file.exists());
    assert!(lib.locate_file(photo.id).is_err());
}
