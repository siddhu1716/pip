fn main() {
    let commands = tauri_build::AppManifest::new().commands(&[
        "pick_screenshot",
        "save_screenshot",
        "search_screenshots",
        "open_screenshot",
        "import_legacy_profile",
        "latest_legacy_import",
        "rollback_legacy_import",
        "search_legacy_items",
        "open_legacy_original",
        "open_legacy_link",
        "work_state",
        "save_checkpoint",
        "resume_checkpoint",
        "start_focus",
        "finish_focus",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(commands))
        .expect("build Pip Desk");
}
