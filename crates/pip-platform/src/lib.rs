use std::path::{Path, PathBuf};
use tauri::WebviewWindow;
use tauri_plugin_dialog::DialogExt;

/// The caller runs the modal picker off the webview's event thread.
pub fn pick_screenshot(parent: &WebviewWindow) -> Result<Option<PathBuf>, String> {
    parent
        .dialog()
        .file()
        .set_parent(parent)
        .set_title("Choose a screenshot")
        .add_filter("Screenshots", &["png", "jpg", "jpeg"])
        .blocking_pick_file()
        .map(|selection| {
            selection
                .into_path()
                .map_err(|_| "Choose an image file on this computer.".to_owned())
        })
        .transpose()
}

/// The core resolves and checks the managed original before calling this adapter.
pub fn open_original(original: &Path) -> Result<(), String> {
    tauri_plugin_opener::open_path(viewer_path(original)?, None::<&str>)
        .map_err(|_| "Pip couldn’t open the saved image in your default viewer.".to_owned())
}

fn viewer_path(original: &Path) -> Result<PathBuf, String> {
    // ShellExecuteExW can reject the verbatim drive prefix returned by canonicalize.
    // Tauri drops it only where the shorter spelling identifies the same file.
    tauri_plugin_dialog::FilePath::from(original)
        .simplified()
        .into_path()
        .map_err(|_| "Pip couldn’t resolve the saved image for your viewer.".to_owned())
}

#[cfg(all(test, windows))]
#[test]
fn the_default_viewer_receives_a_shell_compatible_file_path() {
    let canonical =
        Path::new(r"\\?\C:\Users\Pip\AppData\Roaming\app.pipcompanion.desk\originals\hinge.png");
    let shell_path =
        Path::new(r"C:\Users\Pip\AppData\Roaming\app.pipcompanion.desk\originals\hinge.png");
    assert_eq!(viewer_path(canonical).unwrap(), shell_path);
}

#[test]
fn a_saved_link_can_only_open_a_web_address() {
    assert!(web_address("https://example.org/my-reel?x=1").is_ok());
    assert!(web_address("http://example.org").is_ok());
    for invalid in [
        "file:///C:/Windows/notepad.exe",
        "shell:AppsFolder",
        "https://person:secret@example.org/",
        "javascript:alert(1)",
        "not a URL",
    ] {
        assert!(web_address(invalid).is_err(), "{invalid}");
    }
}
