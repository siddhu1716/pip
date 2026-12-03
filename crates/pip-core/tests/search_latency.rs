use image::{Rgb, RgbImage};
use pip_core::Library;
use std::time::{Duration, Instant};
use tempfile::tempdir;

#[test]
#[ignore = "explicit Windows release-build latency check"]
fn time_offline_search_with_two_hundred_saved_originals() {
    let temp = tempdir().unwrap();
    let profile = temp.path().join("profile");
    let library = Library::open(&profile).unwrap();
    let source = temp.path().join("sketch.png");
    for index in 0..200u8 {
        RgbImage::from_pixel(8, 8, Rgb([index, 64, 92]))
            .save(&source)
            .unwrap();
        library
            .save_screenshot(&source, "Pip", &format!("Drawing number {index:03}"))
            .unwrap();
    }
    drop(library);
    let library = Library::open(&profile).unwrap();
    let mut times = Vec::new();
    for index in (0..200).step_by(4) {
        let query = format!("Drawing number {index:03}");
        let start = Instant::now();
        let results = library.search(&query).unwrap();
        times.push(start.elapsed());
        assert_eq!(results.len(), 1);
        assert_eq!(results[0].reason, query);
    }
    times.sort_unstable();
    let p95 = times[47]; // nearest-rank 95th percentile of 50 samples
    println!(
        "200 distinct local originals, 50 queries: median {:?}, p95 {:?}, max {:?}",
        times[24], p95, times[49]
    );
    assert!(
        p95 < Duration::from_millis(500),
        "local search latency exceeded 500 ms"
    );
}
