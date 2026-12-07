//! Pip's local model: llama.cpp's server running Qwen3.5-2B on this computer.
//! The bundled setup_local.py downloads the pinned files and checks their SHA-256. Pip Desk then
//! runs the server itself, only on 127.0.0.1, and stops it when the Desk quits.
use reqwest::{redirect::Policy, Client};
use serde::Serialize;
use std::{
    io::{BufRead, BufReader, Read},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Mutex, OnceLock,
    },
    time::Duration,
};
use tauri::{ipc::Channel, AppHandle, Manager};

pub const ENGINE: &str = "llama.cpp";
pub const MODEL: &str = "Qwen3.5-2B";
const ADDRESS: &str = "http://127.0.0.1:8097";
/// The pinned files in scripts/setup_local.py, in download order.
const FILES: [(&str, u64); 3] = [
    ("llama-b12900-bin-win-cpu-x64.zip", 25_441_198),
    ("Qwen3.5-2B-Q4_K_M.gguf", 1_280_835_840),
    ("mmproj-F16.gguf", 668_227_264),
];
const BUILD: &str = "b12900";

#[derive(Default)]
pub struct LocalModel {
    server: Mutex<Option<Child>>,
    setup: Mutex<Option<Child>>,
    starting: AtomicBool,
}

impl LocalModel {
    /// Stops the server and any download this Desk started. A server started elsewhere keeps running.
    pub fn stop(&self) {
        for slot in [&self.server, &self.setup] {
            if let Some(mut child) = slot.lock().ok().and_then(|mut s| s.take()) {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

#[derive(Serialize)]
pub struct ModelState {
    supported: bool,
    installed: bool,
    running: bool,
    installing: bool,
    engine: &'static str,
    model: &'static str,
    download_mb: u64,
}

#[derive(Clone, Serialize)]
pub struct Progress {
    percent: u8,
}

fn supported() -> bool {
    cfg!(windows) && std::env::consts::ARCH == "x86_64"
}

fn root() -> Option<PathBuf> {
    std::env::var_os("LOCALAPPDATA").map(|base| PathBuf::from(base).join("PipInference"))
}

fn server_in(root: &Path) -> Option<PathBuf> {
    let mut folders = vec![root.join(BUILD)];
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(&folder).ok()?.flatten() {
            let path = entry.path();
            if path.is_dir() {
                folders.push(path);
            } else if path
                .file_name()
                .is_some_and(|n| n.eq_ignore_ascii_case("llama-server.exe"))
            {
                return Some(path);
            }
        }
    }
    None
}

/// The setup script's record of verified files still matches the files on disk.
fn installed_in(root: &Path, files: &[(&str, u64)]) -> bool {
    let Ok(text) = std::fs::read_to_string(root.join("installation.json")) else {
        return false;
    };
    let Ok(marks) = serde_json::from_str::<serde_json::Value>(&text) else {
        return false;
    };
    files.iter().all(|&(name, size)| {
        marks[name][1].as_u64() == Some(size)
            && std::fs::metadata(root.join(name)).is_ok_and(|m| m.len() == size)
    }) && server_in(root).is_some()
}

fn installed() -> bool {
    root().is_some_and(|root| installed_in(&root, &FILES))
}

fn client() -> Option<&'static Client> {
    static CLIENT: OnceLock<Option<Client>> = OnceLock::new();
    CLIENT
        .get_or_init(|| {
            Client::builder()
                .no_proxy()
                .redirect(Policy::none())
                .timeout(Duration::from_secs(2))
                .build()
                .ok()
        })
        .as_ref()
}

/// Pip's model answers on its loopback port, whoever started it.
async fn serving() -> bool {
    let Some(client) = client() else { return false };
    let healthy = match client.get(format!("{ADDRESS}/health")).send().await {
        Ok(r) if r.status().is_success() => r.json::<serde_json::Value>().await.ok(),
        _ => None,
    };
    if healthy.is_none_or(|v| v["status"] != "ok") {
        return false;
    }
    match client.get(format!("{ADDRESS}/v1/models")).send().await {
        Ok(r) if r.status().is_success() => r
            .json::<serde_json::Value>()
            .await
            .ok()
            .and_then(|v| v["data"].as_array().cloned())
            .is_some_and(|models| models.iter().any(|m| m["id"] == "pip-local")),
        _ => false,
    }
}

/// Accepts only the server the setup script installed, listening on loopback.
fn checked_command(root: &Path, command: Vec<String>) -> Option<Vec<String>> {
    let server = Path::new(command.first()?);
    let host = command
        .windows(2)
        .find(|w| w[0] == "--host")
        .map(|w| w[1].as_str());
    (server.starts_with(root.join(BUILD))
        && server
            .file_name()
            .is_some_and(|n| n.eq_ignore_ascii_case("llama-server.exe"))
        && host == Some("127.0.0.1"))
    .then_some(command)
}

fn providers(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(app
        .path()
        .resource_dir()
        .map_err(|_| "Pip's local model files are missing. Reinstall Pip Desk.")?
        .join("providers"))
}

fn hidden(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    #[cfg(not(windows))]
    let _ = cmd;
}

/// Starts the installed model unless it already answers. Returns once it is ready.
pub async fn start(app: &AppHandle) -> Result<(), String> {
    if serving().await {
        return Ok(());
    }
    if !supported() {
        return Err(unsupported());
    }
    let model = app.state::<LocalModel>();
    if model.starting.swap(true, Ordering::SeqCst) {
        // Another request is already starting it.
        for _ in 0..240 {
            if serving().await {
                return Ok(());
            }
            pause().await;
        }
        return Err("Pip's local model is still starting. Try again in a moment.".into());
    }
    let result = launch(app).await;
    model.starting.store(false, Ordering::SeqCst);
    result
}

async fn launch(app: &AppHandle) -> Result<(), String> {
    let root = root().ok_or("Windows didn't report a local app data folder.")?;
    let dir = providers(app)?;
    let read_root = root.clone();
    let command = tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = Command::new(dir.join("python.exe"));
        cmd.current_dir(&dir)
            .arg("-I")
            .arg(dir.join("setup_local.py"))
            .arg("--command");
        let out = crate::sessions::run_child(cmd, vec![], Duration::from_secs(60)).ok()?;
        checked_command(&read_root, serde_json::from_slice(&out).ok()?)
    })
    .await
    .ok()
    .flatten()
    .ok_or("Download Pip's local model first.")?;
    let log = std::fs::File::create(root.join("server-startup.log"))
        .map_err(|_| "Pip couldn't write to its model folder.")?;
    let mut cmd = Command::new(&command[0]);
    cmd.args(&command[1..])
        .current_dir(&root)
        .stdin(Stdio::null())
        .stdout(
            log.try_clone()
                .map_err(|_| "Pip couldn't write to its model folder.")?,
        )
        .stderr(log);
    hidden(&mut cmd);
    let child = cmd
        .spawn()
        .map_err(|_| "Pip couldn't start its local model.")?;
    let model = app.state::<LocalModel>();
    if let Some(mut old) = model.server.lock().ok().and_then(|mut s| s.replace(child)) {
        let _ = old.kill();
        let _ = old.wait();
    }
    // A cold start loads about 2 GB from disk.
    for _ in 0..240 {
        if serving().await {
            return Ok(());
        }
        let exited = model
            .server
            .lock()
            .ok()
            .is_some_and(|mut s| s.as_mut().is_none_or(|c| !matches!(c.try_wait(), Ok(None))));
        if exited {
            return Err("Pip's local model stopped while starting. Details are in server-startup.log in its model folder.".into());
        }
        pause().await;
    }
    model.stop();
    Err("Pip's local model took too long to start.".into())
}

async fn pause() {
    let _ = tauri::async_runtime::spawn_blocking(|| std::thread::sleep(Duration::from_millis(500)))
        .await;
}

fn unsupported() -> String {
    "Pip's local model needs a 64-bit Intel or AMD Windows PC. Connect your own key instead.".into()
}

/// Turns the setup script's output into overall download progress.
#[derive(Default)]
struct Tracker {
    file: usize,
}

impl Tracker {
    fn read(&mut self, line: &str) -> Option<u8> {
        let line = line.trim();
        if line.starts_with("Verified llama.cpp") {
            return Some(100);
        }
        let (index, percent) = if let Some(rest) = line.strip_prefix("Downloading ") {
            (
                FILES.iter().position(|(name, _)| rest.starts_with(name))?,
                0,
            )
        } else {
            let (name, percent) = line.rsplit_once(' ')?;
            let percent = percent.strip_suffix('%')?.parse::<u64>().ok()?.min(100);
            (FILES.iter().position(|(n, _)| *n == name)?, percent)
        };
        self.file = index;
        let total: u64 = FILES.iter().map(|(_, size)| size).sum();
        let done: u64 = FILES[..index].iter().map(|(_, size)| size).sum::<u64>()
            + FILES[index].1 * percent / 100;
        Some((done * 99 / total) as u8)
    }
}

fn friendly(error: &str) -> String {
    if error.contains("Another Pip setup") {
        "Pip is already setting up its local model.".into()
    } else {
        "The download stopped. Check your connection and try again. Pip keeps what it already downloaded.".into()
    }
}

async fn state(app: &AppHandle) -> ModelState {
    ModelState {
        supported: supported(),
        installed: installed(),
        running: serving().await,
        installing: app
            .state::<LocalModel>()
            .setup
            .lock()
            .is_ok_and(|s| s.is_some()),
        engine: ENGINE,
        model: MODEL,
        download_mb: FILES.iter().map(|(_, size)| size).sum::<u64>() / 1_000_000,
    }
}

#[tauri::command]
pub async fn local_model_state(app: AppHandle) -> ModelState {
    state(&app).await
}

#[tauri::command]
pub async fn start_local_model(app: AppHandle) -> Result<ModelState, String> {
    start(&app).await?;
    Ok(state(&app).await)
}

/// Downloads and verifies the pinned files, then starts the model.
#[tauri::command]
pub async fn install_local_model(
    app: AppHandle,
    on_progress: Channel<Progress>,
) -> Result<ModelState, String> {
    if !supported() {
        return Err(unsupported());
    }
    let dir = providers(&app)?;
    let mut cmd = Command::new(dir.join("python.exe"));
    cmd.current_dir(&dir)
        .arg("-I")
        .arg(dir.join("setup_local.py"))
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    hidden(&mut cmd);
    let (output, errors) = {
        let model = app.state::<LocalModel>();
        let mut slot = model
            .setup
            .lock()
            .map_err(|_| "Reopen Pip Desk and try again.")?;
        if slot.is_some() {
            return Err("Pip is already downloading its local model.".into());
        }
        let mut child = cmd
            .spawn()
            .map_err(|_| "Pip's setup helper is missing. Reinstall Pip Desk.")?;
        let pipes = (child.stdout.take(), child.stderr.take());
        *slot = Some(child);
        pipes
    };
    let handle = app.clone();
    let progress = on_progress.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let errors = std::thread::spawn(move || {
            let mut text = String::new();
            if let Some(e) = errors {
                let _ = e.take(64 * 1024).read_to_string(&mut text);
            }
            text
        });
        let mut tracker = Tracker::default();
        if let Some(output) = output {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Some(percent) = tracker.read(&line) {
                    let _ = progress.send(Progress { percent });
                }
            }
        }
        let message = errors.join().unwrap_or_default();
        let finished = handle
            .state::<LocalModel>()
            .setup
            .lock()
            .ok()
            .and_then(|mut s| s.take())
            .map(|mut child| child.wait().is_ok_and(|status| status.success()));
        match finished {
            Some(true) => Ok(()),
            Some(false) => Err(friendly(&message)),
            None => Err("The download was stopped.".to_owned()),
        }
    })
    .await
    .map_err(|_| "The download stopped.")??;
    let _ = on_progress.send(Progress { percent: 100 });
    start(&app).await?;
    Ok(state(&app).await)
}

/// Starts an installed model in the background when the Desk opens.
pub fn start_when_installed(app: AppHandle) {
    if supported() && installed() {
        tauri::async_runtime::spawn(async move {
            let _ = start(&app).await;
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_pinned_files_match_the_setup_script() {
        let script = std::fs::read_to_string(
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../scripts/setup_local.py"),
        )
        .unwrap()
        .replace("\r\n", "\n");
        assert!(script.contains(&format!("BUILD = \"{BUILD}\"")));
        assert!(script.contains("ARCHIVE = f\"llama-{BUILD}-bin-win-cpu-x64.zip\""));
        assert_eq!(FILES[0].0, format!("llama-{BUILD}-bin-win-cpu-x64.zip"));
        assert!(script.contains(&format!("MODEL = \"{}\"", FILES[1].0)));
        assert!(script.contains(&format!("PROJECTOR = \"{}\"", FILES[2].0)));
        for (_, size) in FILES {
            assert!(
                script.contains(&format!("        {size},\n")),
                "size {size}"
            );
        }
    }

    #[test]
    fn progress_covers_all_three_files_and_never_claims_done_early() {
        let mut tracker = Tracker::default();
        assert_eq!(tracker.read("Downloading llama-b12900-bin-win-cpu-x64.zip (0 of 25,441,198 bytes already present)"), Some(0));
        assert_eq!(
            tracker.read("  llama-b12900-bin-win-cpu-x64.zip 100%"),
            Some(1)
        );
        let model = tracker.read("  Qwen3.5-2B-Q4_K_M.gguf 50%").unwrap();
        assert!((32..=34).contains(&model), "{model}");
        assert_eq!(tracker.read("  mmproj-F16.gguf 100%"), Some(99));
        assert_eq!(
            tracker.read("Verified llama.cpp and both Qwen model files."),
            Some(100)
        );
        assert_eq!(tracker.read("  something else 40%"), None);
        assert_eq!(tracker.read("Ready at http://127.0.0.1:8097/v1"), None);
    }

    #[test]
    fn installed_needs_the_recorded_files_and_the_server() {
        let root = tempfile::tempdir().unwrap();
        let files = [("a.zip", 3u64), ("model.gguf", 4)];
        assert!(!installed_in(root.path(), &files));
        std::fs::write(root.path().join("a.zip"), b"abc").unwrap();
        std::fs::write(root.path().join("model.gguf"), b"abcd").unwrap();
        std::fs::write(
            root.path().join("installation.json"),
            r#"{"a.zip": ["x", 3, 1], "model.gguf": ["y", 4, 1]}"#,
        )
        .unwrap();
        assert!(!installed_in(root.path(), &files), "no server yet");
        let bin = root.path().join(BUILD).join("bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("llama-server.exe"), b"MZ").unwrap();
        assert!(installed_in(root.path(), &files));
        std::fs::write(root.path().join("model.gguf"), b"abcde").unwrap();
        assert!(!installed_in(root.path(), &files), "a changed file");
    }

    #[test]
    fn runs_only_the_installed_server_on_loopback() {
        let root = Path::new(r"C:\Users\me\AppData\Local\PipInference");
        let server = root
            .join(BUILD)
            .join("llama-server.exe")
            .display()
            .to_string();
        let ok = vec![
            server.clone(),
            "--host".into(),
            "127.0.0.1".into(),
            "--port".into(),
            "8097".into(),
        ];
        assert!(checked_command(root, ok).is_some());
        assert!(checked_command(
            root,
            vec![server.clone(), "--host".into(), "0.0.0.0".into()]
        )
        .is_none());
        assert!(checked_command(
            root,
            vec![
                r"C:\Windows\System32\cmd.exe".into(),
                "--host".into(),
                "127.0.0.1".into()
            ]
        )
        .is_none());
        assert!(checked_command(root, vec![]).is_none());
    }
}
