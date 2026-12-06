use pip_core::capture::{crop, jpeg, png, Area};
use pip_core::Library;

fn frame(width: u32, height: u32) -> Vec<u8> {
    (0..width * height)
        .flat_map(|i| [(i % width) as u8, (i / width) as u8, 7, 255])
        .collect()
}

#[test]
fn an_area_is_clamped_to_the_frame_and_too_small_areas_are_refused() {
    let area = Area::from_fractions(200, 100, -0.1, 0.5, 0.6, 0.9).unwrap();
    assert_eq!(
        area,
        Area {
            x: 0,
            y: 50,
            width: 100,
            height: 50
        }
    );
    let whole = Area::from_fractions(200, 100, 0.0, 0.0, 1.0, 1.0).unwrap();
    assert_eq!(
        whole,
        Area {
            x: 0,
            y: 0,
            width: 200,
            height: 100
        }
    );
    assert!(Area::from_fractions(200, 100, 0.5, 0.5, 0.01, 0.01).is_none());
    assert!(Area::from_fractions(200, 100, f64::NAN, 0.0, 1.0, 1.0).is_none());
    assert!(Area::from_fractions(200, 100, 1.2, 0.0, 0.5, 1.0).is_none());
    let noisy = Area::from_fractions(100, 50, 0.6, 0.4, 0.1, 0.2).unwrap();
    assert_eq!(
        noisy,
        Area {
            x: 60,
            y: 20,
            width: 10,
            height: 10
        }
    );
}

#[test]
fn a_crop_holds_exactly_the_chosen_pixels() {
    let pixels = frame(40, 30);
    let part = crop(
        40,
        30,
        &pixels,
        Area {
            x: 10,
            y: 5,
            width: 8,
            height: 6,
        },
    );
    assert_eq!(part.len(), 8 * 6 * 4);
    assert_eq!(&part[..4], &[10, 5, 7, 255]);
    assert_eq!(&part[part.len() - 4..], &[17, 10, 7, 255]);
}

#[test]
fn the_model_copy_is_a_scaled_jpeg_and_the_saved_copy_is_a_lossless_png() {
    let pixels = frame(400, 100);
    let small = image::load_from_memory(&jpeg(400, 100, &pixels, 200)).unwrap();
    assert_eq!((small.width(), small.height()), (200, 50));
    let kept = image::load_from_memory(&jpeg(40, 10, &frame(40, 10), 200)).unwrap();
    assert_eq!((kept.width(), kept.height()), (40, 10));
    let lossless = image::load_from_memory(&png(400, 100, &pixels))
        .unwrap()
        .into_rgba8();
    assert_eq!(lossless.into_raw(), pixels);
}

#[test]
fn a_saved_window_is_named_after_its_title_and_found_by_it() {
    let profile = tempfile::tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    let image = png(64, 48, &frame(64, 48));
    let saved = library
        .save_window(&image, "Q3 plan: draft/v2 * final? — Docs")
        .unwrap();
    assert_eq!(saved.filename, "Q3 plan draft v2 final — Docs.png");
    assert_eq!(saved.origin, "Window capture");
    assert_eq!((saved.project.as_str(), saved.reason.as_str()), ("", ""));
    assert_eq!(library.original_bytes(&saved.id).unwrap(), image);
    assert_eq!(library.search("q3 plan").unwrap(), vec![saved.clone()]);
    // Saving the same pixels again keeps one stored original.
    assert_eq!(
        library
            .save_window(&image, "Q3 plan: draft/v2 * final? — Docs")
            .unwrap(),
        saved
    );
    assert_eq!(
        library.save_window(&image, " \u{7} ").unwrap().filename,
        "Window.png"
    );
}

#[test]
fn only_a_png_from_pips_encoder_can_be_saved_as_a_window() {
    let profile = tempfile::tempdir().unwrap();
    let library = Library::open(profile.path()).unwrap();
    assert!(library.save_window(b"not an image", "Notes").is_err());
    assert!(library
        .save_window(&jpeg(8, 8, &frame(8, 8), 8), "Notes")
        .is_err());
}
