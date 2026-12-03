use std::path::{Path, PathBuf};
use tauri::WebviewWindow;
use tauri_plugin_dialog::DialogExt;
#[cfg(windows)]
mod windows_viewer;

pub fn open_codex_thread(id: &str) -> Result<(), String> {
    tauri_plugin_opener::open_url(format!("codex://threads/{id}"), None::<&str>)
        .map_err(|_| "Windows could not open this thread in Codex.".into())
}

pub fn open_editor_session(project: &Path, id: &str, scheme: Option<&str>) -> Result<(), String> {
    use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
    let file = tauri::Url::from_directory_path(project).map_err(|_| "Invalid workspace.")?;
    let mut uri = tauri::Url::parse(&format!("vscode://file{}", file.path()))
        .map_err(|_| "Invalid workspace.")?;
    let resource = match scheme {
        None => format!("vscode-chat-session://local/{}", URL_SAFE_NO_PAD.encode(id)),
        Some(s @ ("copilotcli" | "copilot-cli")) => format!("{s}:/{id}"),
        _ => return Err("This session has no supported editor address.".into()),
    };
    uri.query_pairs_mut().append_pair("session", &resource);
    tauri_plugin_opener::open_url(uri.as_str(), None::<&str>)
        .map_err(|_| "Windows could not open this chat in VS Code.".into())
}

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

pub fn pick_legacy_profile(parent: &WebviewWindow) -> Result<Option<PathBuf>, String> {
    let picker = parent
        .dialog()
        .file()
        .set_parent(parent)
        .set_title("Choose your old Pip folder");
    #[cfg(windows)]
    let picker = {
        use tauri::Manager;
        let known = parent
            .path()
            .local_data_dir()
            .ok()
            .map(|base| base.join("DeskBuddyPersonal"));
        match known.filter(|folder| folder.join("journal.sqlite").is_file()) {
            Some(folder) => picker.set_directory(folder),
            None => picker,
        }
    };
    picker
        .blocking_pick_folder()
        .map(|folder| {
            folder
                .into_path()
                .map_err(|_| "Choose a local Pip folder.".to_owned())
        })
        .transpose()
}

fn web_address(address: &str) -> Result<tauri::Url, String> {
    let invalid = || "This save does not contain a web link Pip can open.".to_owned();
    let url = tauri::Url::parse(address).map_err(|_| invalid())?;
    if !matches!(url.scheme(), "http" | "https")
        || !url.has_host()
        || !url.username().is_empty()
        || url.password().is_some()
        || address.contains('\\')
        || address.chars().any(char::is_control)
    {
        return Err(invalid());
    }
    Ok(url)
}

pub fn open_saved_link(address: &str) -> Result<(), String> {
    let url = web_address(address)?;
    tauri_plugin_opener::open_url(url.as_str(), None::<&str>)
        .map_err(|_| "Pip couldn’t open the saved link in your default browser.".to_owned())
}

/// The core resolves and checks the managed original before calling this adapter.
pub fn open_original(original: &Path) -> Result<(), String> {
    let path = viewer_path(original)?;
    #[cfg(windows)]
    {
        windows_viewer::open(&path)
    }
    #[cfg(not(windows))]
    {
        tauri_plugin_opener::open_path(path, None::<&str>)
            .map_err(|_| "Pip couldn’t open the saved image in your default viewer.".to_owned())
    }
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
