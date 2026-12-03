fn main() {
    let commands = tauri_build::AppManifest::new().commands(&[
        "pick_screenshot",
        "save_screenshot",
        "search_screenshots",
        "open_screenshot",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(commands))
        .expect("build Pip Desk");
}
