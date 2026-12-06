//! Receives from paired phones while receiving is on. Pip Desk serves the phones itself and
//! keeps its certificate key in Credential Manager or Keychain. The words in new phone
//! screenshots are read here; the Python transports then suggest topics where Python is present.
use keyring::{Entry, Error};
use pip_core::migration::phone::PhoneInbox;
use pip_link::{Invite, KeyStore, Options, Phone, Receiver, Saved, PORT};
use serde::Serialize;
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        mpsc::{self, RecvTimeoutError},
        Arc, Mutex,
    },
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, State};

const STOPPED: &str = "Pip's phone receiver stopped. Turn receiving off and on again.";
const VAULT: &str = "Pip could not access your system credential store.";
/// Failed reading and topic suggestions are retried this often, as the Python receiver did.
const RETRY: Duration = Duration::from_secs(300);
/// A stuck topic suggestion mustn't hold back the next one.
const LEARNING_LIMIT: Duration = Duration::from_secs(600);

#[derive(Default)]
pub struct PhoneLink(Mutex<Option<Receiver>>);

#[derive(Serialize)]
pub struct LinkState {
    receiving: bool,
    address: String,
    phones: Vec<Phone>,
}

fn state(receiver: &Receiver) -> Result<LinkState, String> {
    Ok(LinkState {
        receiving: true,
        address: receiver.url().to_owned(),
        phones: receiver.phones()?,
    })
}

fn off() -> LinkState {
    LinkState {
        receiving: false,
        address: String::new(),
        phones: vec![],
    }
}

/// The certificate's private key, in Credential Manager on Windows and Keychain on a Mac.
struct Credentials;

fn entry() -> Result<Entry, String> {
    Entry::new("Pip Desk", "phone-link-certificate").map_err(|_| VAULT.to_owned())
}

impl KeyStore for Credentials {
    fn load(&self) -> Result<Option<String>, String> {
        match entry()?.get_password() {
            Ok(saved) => Ok(Some(saved)),
            Err(Error::NoEntry) => Ok(None),
            Err(_) => Err(VAULT.into()),
        }
    }

    fn save(&self, secret: &str) -> Result<(), String> {
        entry()?.set_password(secret).map_err(|_| VAULT.into())
    }
}

/// How this computer runs the Python transports' topic suggestions, if it has Python.
struct Learning {
    python: PathBuf,
    isolated: bool,
    folder: PathBuf,
    profile: PathBuf,
}

impl Learning {
    fn find(app: &AppHandle, profile: &Path) -> Option<Self> {
        let resources = app.path().resource_dir().ok()?;
        let folder = resources.join("phone");
        if !folder.join("phone_memory.py").is_file() {
            return None;
        }
        // The Windows installer bundles Python. A Mac uses Python 3.12 from python.org or Homebrew.
        let bundled = resources.join("providers").join("python.exe");
        let (python, isolated) = if bundled.is_file() {
            (bundled, true)
        } else if cfg!(target_os = "macos") {
            let python = [
                "/opt/homebrew/bin/python3.12",
                "/usr/local/bin/python3.12",
                "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12",
            ]
            .into_iter()
            .map(PathBuf::from)
            .find(|path| path.is_file())?;
            (python, false)
        } else {
            (
                PathBuf::from(if cfg!(windows) { "python" } else { "python3" }),
                false,
            )
        };
        Some(Self {
            python,
            isolated,
            folder,
            profile: profile.to_owned(),
        })
    }

    fn run(&self) {
        let mut command = Command::new(&self.python);
        if self.isolated {
            command.arg("-I");
        }
        command
            .current_dir(&self.folder)
            .arg(self.folder.join("phone_memory.py"))
            .arg("--profile")
            .arg(&self.profile)
            .arg("process")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let Ok(mut child) = command.spawn() else {
            return;
        };
        let deadline = Instant::now() + LEARNING_LIMIT;
        while matches!(child.try_wait(), Ok(None)) {
            if Instant::now() > deadline {
                let _ = child.kill();
                break;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        let _ = child.wait();
    }
}

/// Reads the words in phone screenshots that have none yet. A picture without words is tried
/// once per session. Returns how many it read.
fn read_text(
    inbox: &PhoneInbox,
    unreadable: &mut HashSet<String>,
    read: impl Fn(&[u8]) -> Result<String, String>,
) -> usize {
    let limit = 50 + unreadable.len() as u32;
    let Ok(waiting) = inbox.images_without_text(limit) else {
        return 0;
    };
    let mut count = 0;
    for (id, original) in waiting {
        if unreadable.contains(&id) {
            continue;
        }
        let Ok(image) = fs::read(&original) else {
            continue;
        };
        match read(&image) {
            Ok(text) if inbox.set_text(&id, &text).unwrap_or(false) => count += 1,
            Ok(_) => {
                unreadable.insert(id);
            }
            // No reader on this computer, such as a Mac or Windows without an OCR language.
            Err(_) => break,
        }
    }
    count
}

/// One pass at a time: read new screenshots, then suggest topics and transcribe clips.
fn read_captures(profile: &Path, learning: Option<Learning>, waiting: mpsc::Receiver<()>) {
    let mut unreadable = HashSet::new();
    loop {
        if let Err(RecvTimeoutError::Disconnected) = waiting.recv_timeout(RETRY) {
            break;
        }
        // Captures that arrived together need one pass.
        while waiting.try_recv().is_ok() {}
        let Ok(inbox) = PhoneInbox::open(profile) else {
            continue;
        };
        read_text(&inbox, &mut unreadable, pip_platform::screenshot_text);
        if let Some(learning) = &learning {
            if inbox.learning_due().unwrap_or(false) {
                learning.run();
            }
        }
    }
}

fn start(app: &AppHandle) -> Result<Receiver, String> {
    let host = pip_link::lan_address().ok_or(
        "Connect this laptop to a home or office Wi-Fi or wired network to receive from your phone.",
    )?;
    let data = app.path().app_data_dir().map_err(|_| STOPPED)?;
    let profile = data.join("phone-inbox");
    let (wake, waiting) = mpsc::channel();
    let saved = wake.clone();
    let receiver = Receiver::start(Options {
        profile: profile.clone(),
        host,
        port: PORT,
        name: pip_link::laptop_name(),
        keys: Arc::new(Credentials),
        saved: Arc::new(move |_: Saved| {
            let _ = saved.send(());
        }),
        // Without the index, phones see approvals as off.
        approvals: pip_core::sessions::Index::open(&data).ok(),
    })?;
    let learning = Learning::find(app, &profile);
    // The reader stops when the receiver, which holds the other sender, is gone.
    std::thread::Builder::new()
        .name("Pip phone text".into())
        .spawn(move || read_captures(&profile, learning, waiting))
        .map_err(|_| STOPPED)?;
    // Earlier captures may still be waiting for their text.
    let _ = wake.send(());
    Ok(receiver)
}

fn preference(app: &AppHandle) -> Option<PathBuf> {
    Some(app.path().app_data_dir().ok()?.join("phone-link.json"))
}

fn remember(app: &AppHandle, receiving: bool) {
    if let Some(path) = preference(app) {
        let _ = fs::write(path, json!({ "receiving": receiving }).to_string());
    }
}

fn wanted(app: &AppHandle) -> bool {
    preference(app)
        .and_then(|path| fs::read(path).ok())
        .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).ok())
        .and_then(|saved| saved["receiving"].as_bool())
        .unwrap_or(false)
}

/// Starts receiving at launch if the user left it on.
pub fn resume(app: AppHandle) {
    if !wanted(&app) {
        return;
    }
    std::thread::spawn(move || {
        let Ok(receiver) = start(&app) else {
            return;
        };
        let link = app.state::<PhoneLink>();
        if let Ok(mut current) = link.0.lock() {
            if current.is_none() && wanted(&app) {
                *current = Some(receiver);
            }
        };
    });
}

#[tauri::command(async)]
pub fn phone_link_state(link: State<'_, PhoneLink>) -> Result<LinkState, String> {
    let current = link.0.lock().map_err(|_| STOPPED)?;
    current.as_ref().map_or(Ok(off()), state)
}

#[tauri::command(async)]
pub fn set_phone_link(
    app: AppHandle,
    link: State<'_, PhoneLink>,
    receiving: bool,
) -> Result<LinkState, String> {
    let mut current = link.0.lock().map_err(|_| STOPPED)?;
    // Stop the previous receiver before listening again on the same port.
    *current = None;
    if !receiving {
        remember(&app, false);
        return Ok(off());
    }
    let receiver = start(&app)?;
    let started = state(&receiver)?;
    *current = Some(receiver);
    remember(&app, true);
    Ok(started)
}

#[tauri::command(async)]
pub fn pair_phone(link: State<'_, PhoneLink>) -> Result<Invite, String> {
    let current = link.0.lock().map_err(|_| STOPPED)?;
    let receiver = current
        .as_ref()
        .ok_or("Turn on receiving from phones first.")?;
    receiver.invite("Phone")
}

#[tauri::command(async)]
pub fn remove_phone(link: State<'_, PhoneLink>, id: String) -> Result<LinkState, String> {
    let current = link.0.lock().map_err(|_| STOPPED)?;
    let receiver = current
        .as_ref()
        .ok_or("Turn on receiving from phones first.")?;
    receiver.revoke(&id)?;
    state(receiver)
}

#[cfg(test)]
mod tests {
    use super::*;
    use pip_core::migration::phone::Capture;

    const PNG: &[u8] = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR phone screenshot";

    #[test]
    fn the_desk_reads_each_new_phone_screenshot_once() {
        let dir = tempfile::tempdir().unwrap();
        let inbox = PhoneInbox::open(dir.path()).unwrap();
        let mut unreadable = HashSet::new();
        let screenshot = |bytes: &'static [u8]| Capture::Media {
            bytes,
            extension: ".png",
        };
        inbox.save(screenshot(PNG), "", "Phone app").unwrap();

        // Without a reader on this computer the screenshot waits for the next pass.
        assert_eq!(
            read_text(&inbox, &mut unreadable, |_| Err("no OCR".into())),
            0
        );
        assert_eq!(inbox.images_without_text(10).unwrap().len(), 1);

        // A picture without words isn't read again in this session.
        assert_eq!(read_text(&inbox, &mut unreadable, |_| Ok(String::new())), 0);
        let read = |_: &[u8]| -> Result<String, String> { panic!("read twice") };
        assert_eq!(read_text(&inbox, &mut unreadable, read), 0);

        let words = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR import error";
        inbox.save(screenshot(words), "", "Phone app").unwrap();
        let read = |image: &[u8]| Ok(String::from_utf8_lossy(&image[16..]).into_owned());
        assert_eq!(read_text(&inbox, &mut unreadable, read), 1);
        assert_eq!(inbox.search("import error", 4).unwrap().len(), 1);
    }
}
