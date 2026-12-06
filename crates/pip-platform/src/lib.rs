use std::path::{Path, PathBuf};
use tauri::WebviewWindow;
use tauri_plugin_dialog::DialogExt;
pub mod capture;
#[cfg(windows)]
mod windows_capture;
#[cfg(windows)]
mod windows_ocr;
#[cfg(windows)]
mod windows_viewer;

/// Reads the words in a PNG or JPEG with the operating system's text recognition.
/// An error means no reader is available now. The Mac reader is not implemented yet.
pub fn screenshot_text(image: &[u8]) -> Result<String, String> {
    #[cfg(windows)]
    return windows_ocr::read(image);
    #[cfg(not(windows))]
    {
        let _ = image;
        Err("Searching the words in screenshots isn't available on this Mac yet.".into())
    }
}

pub fn open_codex_thread(id: &str) -> Result<(), String> {
    tauri_plugin_opener::open_url(format!("codex://threads/{id}"), None::<&str>)
        .map_err(|_| "Windows could not open this thread in Codex.".into())
}

pub fn open_editor_session(project: &Path, id: &str, scheme: Option<&str>) -> Result<(), String> {
    let uri = editor_session_url(project, id, scheme)?;
    tauri_plugin_opener::open_url(uri.as_str(), None::<&str>)
        .map_err(|_| "Windows could not open this chat in VS Code.".into())
}

fn editor_session_url(
    project: &Path,
    id: &str,
    scheme: Option<&str>,
) -> Result<tauri::Url, String> {
    use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
    let file = tauri::Url::from_directory_path(project).map_err(|_| "Invalid workspace.")?;
    let mut uri = tauri::Url::parse(&format!("vscode://file{}", file.path()))
        .map_err(|_| "Invalid workspace.")?;
    let resource = match scheme {
        None => format!("vscode-chat-session://local/{}", URL_SAFE_NO_PAD.encode(id)),
        Some(s @ ("copilotcli" | "copilot-cli" | "agent-host-copilotcli")) => format!("{s}:/{id}"),
        _ => return Err("This session has no supported editor address.".into()),
    };
    uri.query_pairs_mut().append_pair("session", &resource);
    Ok(uri)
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

pub fn pick_search_folder(parent: &WebviewWindow) -> Result<Option<PathBuf>, String> {
    parent
        .dialog()
        .file()
        .set_parent(parent)
        .set_title("Choose a folder to search")
        .blocking_pick_folder()
        .map(|p| {
            p.into_path()
                .map_err(|_| "Choose a local folder.".to_owned())
        })
        .transpose()
}

pub fn reveal_file(path: &Path) -> Result<(), String> {
    let path = viewer_path(path)?;
    tauri_plugin_opener::reveal_item_in_dir(path)
        .map_err(|_| "Could not show this file in its folder.".to_owned())
}

pub fn photo_data(bytes: &[u8]) -> String {
    use base64::{engine::general_purpose::STANDARD, Engine};
    format!("data:image/jpeg;base64,{}", STANDARD.encode(bytes))
}

fn whatsapp_number(number: &str) -> Result<&str, String> {
    let number = number.trim();
    let digits = number.strip_prefix('+').unwrap_or(number);
    if (7..=15).contains(&digits.len())
        && !digits.starts_with('0')
        && digits.bytes().all(|b| b.is_ascii_digit())
    {
        Ok(digits)
    } else {
        Err("Use a full international phone number.".into())
    }
}

fn whatsapp_url(number: &str, text: &str) -> Result<tauri::Url, String> {
    let number = whatsapp_number(number)?;
    if text.chars().count() > 3000 {
        return Err("Dictate a shorter message.".into());
    }
    let mut url = tauri::Url::parse("whatsapp://send").unwrap();
    url.query_pairs_mut().append_pair("phone", number);
    if !text.is_empty() {
        url.query_pairs_mut().append_pair("text", text);
    }
    Ok(url)
}

#[test]
fn native_chat_encodes_the_message_without_changing_the_recipient() {
    assert!(whatsapp_url("++15550100001", "").is_err());
    assert!(whatsapp_url("invalid", "").is_err());
    let url = whatsapp_url("+15550100001", "hello &phone=other").unwrap();
    assert_eq!(url.scheme(), "whatsapp");
    assert_eq!(
        url.query_pairs().into_owned().collect::<Vec<_>>(),
        vec![
            ("phone".to_owned(), "15550100001".to_owned()),
            ("text".to_owned(), "hello &phone=other".to_owned())
        ]
    );
    assert_eq!(
        whatsapp_url("+15550100001", "")
            .unwrap()
            .query_pairs()
            .count(),
        1
    );
}

pub fn whatsapp_chat(number: &str, text: &str) -> Result<(), String> {
    let url = whatsapp_url(number, text)?;
    tauri_plugin_opener::open_url(url.as_str(), None::<&str>)
        .map_err(|_| "Install and sign in to WhatsApp Desktop to open this chat.".into())
}

pub fn whatsapp_draft(number: &str, text: &str) -> Result<(), String> {
    let number = whatsapp_number(number)?;
    if text.trim().is_empty() || text.chars().count() > 3000 {
        return Err(
            "Enter an international phone number and a message of up to 3,000 characters.".into(),
        );
    }
    let mut url =
        tauri::Url::parse(&format!("https://wa.me/{number}")).map_err(|_| "Invalid number.")?;
    url.query_pairs_mut().append_pair("text", text);
    open_saved_link(url.as_str())
}

pub fn open_prompt(provider: &str, text: &str) -> Result<(), String> {
    if text.trim().is_empty() || text.chars().count() > 3000 {
        return Err("Enter a prompt of up to 3,000 characters.".into());
    }
    let (base, key) = match provider {
        "claude" => ("claude-cli://open", "q"),
        "codex" => ("codex://threads/new", "prompt"),
        _ => return Err("Choose Claude Code or Codex.".into()),
    };
    let mut url = tauri::Url::parse(base).unwrap();
    url.query_pairs_mut().append_pair(key, text);
    tauri_plugin_opener::open_url(url.as_str(), None::<&str>).map_err(|_| {
        "Open the provider once to register its app link, then retry or copy the prompt.".into()
    })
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
fn editor_reopen_preserves_the_indexed_copilot_harness() {
    let id = "9e07660c-461a-46b3-93e0-6cda16d55b9b";
    let workspace = Path::new(r"C:\Work\Pip #1");
    for scheme in ["agent-host-copilotcli", "copilotcli", "copilot-cli"] {
        let uri = editor_session_url(workspace, id, Some(scheme)).unwrap();
        assert_eq!(uri.path(), "/C:/Work/Pip%20%231/");
        let (key, resource) = uri.query_pairs().next().unwrap();
        assert_eq!(key, "session");
        assert_eq!(resource, format!("{scheme}:/{id}"));
    }
    assert!(editor_session_url(workspace, id, Some("file")).is_err());
}

#[cfg(all(test, windows))]
#[test]
#[ignore = "opens a disposable VS Code profile; requires Windows, VS Code and Python"]
fn reopen_two_editor_created_conversations() {
    use std::io::{BufRead, BufReader, Write};
    use std::process::{Command, Stdio};

    let script = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../scripts/desk-acceptance/editor_history.py");
    let mut verifier = Command::new("python")
        .arg(script)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("start editor acceptance");
    let mut input = verifier.stdin.take().unwrap();
    let mut checked = 0;
    for line in BufReader::new(verifier.stdout.take().unwrap()).lines() {
        let line = line.unwrap();
        let (id, workspace) = line.split_once('\t').expect("indexed editor session");
        let url = editor_session_url(Path::new(workspace), id, None).unwrap();
        writeln!(input, "{url}").unwrap();
        input.flush().unwrap();
        checked += 1;
    }
    assert!(verifier.wait().unwrap().success());
    assert_eq!(checked, 2, "both conversations must reopen");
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
