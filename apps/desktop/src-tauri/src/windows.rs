use crate::sessions::run_child;
use pip_core::sessions::{Observation, Source, Status};
use serde::Deserialize;
use std::{
    env,
    path::{Path, PathBuf},
    process::Command,
    sync::{Mutex, OnceLock},
    time::{Duration, Instant},
};

fn system(exe: &str) -> Result<PathBuf, String> {
    Ok(
        PathBuf::from(env::var_os("SystemRoot").ok_or("Windows is unavailable.")?)
            .join("System32")
            .join(exe),
    )
}
fn powershell(script: &str) -> Result<Command, String> {
    let mut proc = Command::new(system("WindowsPowerShell/v1.0/powershell.exe")?);
    proc.args([
        "-NoLogo",
        "-NonInteractive",
        "-NoProfile",
        "-Command",
        script,
    ]);
    Ok(proc)
}
fn editor() -> Option<PathBuf> {
    [
        ("LOCALAPPDATA", "Programs/Microsoft VS Code/Code.exe"),
        ("ProgramFiles", "Microsoft VS Code/Code.exe"),
        ("ProgramFiles(x86)", "Microsoft VS Code/Code.exe"),
    ]
    .into_iter()
    .filter_map(|(var, suffix)| env::var_os(var).map(|v| PathBuf::from(v).join(suffix)))
    .find(|p| p.is_file())
}

#[derive(Deserialize)]
struct App {
    #[serde(rename = "Name")]
    name: String,
    #[serde(rename = "AppID")]
    id: String,
}
type Catalog = Mutex<Option<(Instant, Vec<App>)>>;
static APPS: OnceLock<Catalog> = OnceLock::new();
fn launch_named(name: &str, app: &tauri::AppHandle) -> Result<String, String> {
    use tauri::Manager;
    let mut cache = APPS
        .get_or_init(Mutex::default)
        .lock()
        .map_err(|_| "Open the Desk again.")?;
    let fresh = cache
        .as_ref()
        .is_some_and(|(at, _)| at.elapsed() < Duration::from_secs(300));
    for attempt in 0..2 {
        if !fresh || attempt == 1 {
            let script="[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); ConvertTo-Json -InputObject @(Get-StartApps | Select-Object Name,AppID) -Compress";
            let dir = app
                .path()
                .resource_dir()
                .map_err(|_| "Cannot find local app discovery.")?
                .join("providers");
            let mut native = Command::new(dir.join("PipApps.exe"));
            native.current_dir(&dir);
            let bytes = run_child(native, vec![], Duration::from_secs(5))
                .or_else(|_| run_child(powershell(script)?, vec![], Duration::from_secs(8)))?;
            let entries: Vec<App> =
                serde_json::from_slice(&bytes).map_err(|_| "Windows could not list its apps.")?;
            *cache = Some((Instant::now(), entries));
        }
        if let Some((_, apps)) = cache.as_ref() {
            let matches: Vec<_> = apps
                .iter()
                .filter(|app| app.name.eq_ignore_ascii_case(name))
                .collect();
            let matches = if matches.is_empty() {
                apps.iter()
                    .filter(|a| {
                        name.len() >= 3
                            && a.name
                                .to_lowercase()
                                .split_whitespace()
                                .any(|w| w == name.to_lowercase())
                    })
                    .collect()
            } else {
                matches
            };
            match matches.as_slice() {
                [app] => {
                    Command::new(system("../explorer.exe")?)
                        .arg(format!("shell:AppsFolder\\{}", app.id))
                        .spawn()
                        .map_err(|_| "Windows could not open this app.")?;
                    return Ok(format!("Opening {}.", app.name));
                }
                [] if attempt == 0 && fresh => continue,
                [] => return Err(format!("I couldn’t find {name} on this PC.")),
                many => {
                    return Ok(format!(
                        "Which app? {}",
                        many.iter()
                            .take(5)
                            .map(|a| a.name.as_str())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ))
                }
            }
        }
    }
    Err("Windows could not resolve the app.".into())
}
#[tauri::command(async)]
pub fn launch_app(app: tauri::AppHandle, name: String) -> Result<String, String> {
    if !cfg!(windows) {
        return Err("App launching is available on Windows.".into());
    }
    let name = name.trim();
    if name.is_empty() || name.len() > 100 || name.chars().any(char::is_control) {
        return Err("Say an app or folder name.".into());
    }
    let target = name.to_lowercase();
    if ["vs code", "vscode", "visual studio code", "code"].contains(&target.as_str()) {
        Command::new(editor().ok_or("I couldn’t find VS Code on this PC.")?)
            .spawn()
            .map_err(|_| "Windows couldn’t open VS Code.")?;
        return Ok("Opening VS Code.".into());
    }
    if let Some(folder) = [
        "Downloads",
        "Desktop",
        "Documents",
        "Pictures",
        "Music",
        "Videos",
    ]
    .into_iter()
    .find(|f| f.eq_ignore_ascii_case(name))
    {
        Command::new(system("../explorer.exe")?)
            .arg(format!("shell:{folder}"))
            .spawn()
            .map_err(|_| "Windows couldn’t open the folder.")?;
        return Ok(format!("Opening {folder}."));
    }
    launch_named(name, &app)
}
fn local_project(project: &str) -> Option<&Path> {
    let path = Path::new(project);
    (project.as_bytes().get(1) == Some(&b':') && path.is_absolute() && path.is_dir())
        .then_some(path)
}

pub fn open_project(project: &str) -> Result<String, String> {
    let folder = local_project(project).ok_or("That project folder is unavailable on this PC.")?;
    Command::new(system("../explorer.exe")?)
        .arg(folder)
        .spawn()
        .map_err(|_| "Windows could not open the project folder.")?;
    Ok("Opening the project folder.".into())
}

pub fn reopen(row: &Observation) -> Result<String, String> {
    if !cfg!(windows) {
        return Err("Reopen this session on its Windows PC.".into());
    }
    let id = uuid::Uuid::parse_str(&row.id)
        .map_err(|_| "This session has no supported reopen address.")?
        .to_string();
    if row.source == Source::Codex {
        pip_platform::open_codex_thread(&id)?;
    } else if row.source == Source::VsCode {
        let project = local_project(&row.project)
            .ok_or("This editor session has no local workspace link.")?;
        pip_platform::open_editor_session(project, &id)?;
    } else {
        let project = local_project(&row.project)
            .ok_or("The session’s original project folder is unavailable.")?;
        let (exe, args) = match row.source {
            Source::Claude
                if matches!(
                    row.status,
                    Status::Working | Status::NeedsInput | Status::Unknown
                ) =>
            {
                ("claude.exe", vec!["attach", id.as_str()])
            }
            Source::Claude => ("claude.exe", vec!["--resume", id.as_str()]),
            Source::Copilot => ("copilot.exe", vec!["--resume", id.as_str()]),
            _ => return Err("Unknown provider.".into()),
        };
        let mut paths = Vec::new();
        if let Some(home) = env::var_os("USERPROFILE") {
            paths.push(PathBuf::from(home).join(".local/bin"));
        }
        if let Some(base) = env::var_os("LOCALAPPDATA") {
            paths.extend(
                ["PipTools/bin", "Microsoft/WinGet/Links"].map(|p| PathBuf::from(&base).join(p)),
            );
        }
        if let Some(path) = env::var_os("PATH") {
            paths.extend(env::split_paths(&path).filter(|p| p.is_absolute()));
        }
        let binary = paths
            .into_iter()
            .map(|p| p.join(exe))
            .find(|p| p.is_file())
            .ok_or("Install the provider CLI to reopen this session.")?;
        let mut proc = Command::new(binary);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            proc.creation_flags(0x10);
        }
        proc.current_dir(project)
            .args(args)
            .spawn()
            .map_err(|_| "The session could not be reopened.")?;
    }
    Ok("Opening the session in its provider.".into())
}

fn speech_worker(app: &tauri::AppHandle, mode: &str) -> Result<Command, String> {
    use tauri::Manager;
    let dir = app
        .path()
        .resource_dir()
        .map_err(|_| "Speech resources unavailable.")?
        .join("providers");
    let mut cmd = Command::new(dir.join("PipSpeech.exe"));
    cmd.current_dir(dir).arg(mode);
    Ok(cmd)
}
#[tauri::command(async)]
pub fn prepare_command_speech(
    app: tauri::AppHandle,
    workers: tauri::State<'_, crate::whisper::SpeechWorkers>,
) -> Result<(), String> {
    use tauri::Manager;
    if !cfg!(windows) {
        return Err("Windows speech is unavailable.".into());
    }
    let dir = app
        .path()
        .resource_dir()
        .map_err(|_| "Local speech unavailable.")?
        .join("providers");
    workers.transcribe(&dir, &[]).map(|_| ())
}

#[tauri::command(async)]
pub fn transcribe_command(
    app: tauri::AppHandle,
    request: tauri::ipc::Request<'_>,
    workers: tauri::State<'_, crate::whisper::SpeechWorkers>,
) -> Result<String, String> {
    let tauri::ipc::InvokeBody::Raw(wav) = request.body() else {
        return Err("Send command audio.".into());
    };
    if wav.len() < 44 || wav.len() > 1_000_044 || &wav[..4] != b"RIFF" || &wav[8..12] != b"WAVE" {
        return Err("Record a command of up to 30 seconds.".into());
    }
    if request
        .headers()
        .get("x-pip-recognizer")
        .and_then(|h| h.to_str().ok())
        == Some("whisper")
    {
        use tauri::Manager;
        let dir = app
            .path()
            .resource_dir()
            .map_err(|_| "Local speech unavailable.")?
            .join("providers");
        let transcript = workers.transcribe(&dir, wav)?;
        if transcript.is_empty() {
            return Err("No speech recognized. Try again or type a command.".into());
        }
        return Ok(transcript);
    }
    let bytes = run_child(
        speech_worker(&app, "recognize")?,
        wav.clone(),
        Duration::from_secs(12),
    )?;
    let text = String::from_utf8(bytes).map_err(|_| "Try speaking again.")?;
    if text.trim().is_empty() {
        return Err("I couldn’t make that out. Try again or type the command.".into());
    }
    Ok(text.trim().into())
}
#[tauri::command(async)]
pub fn synthesize_reply(
    app: tauri::AppHandle,
    text: String,
    workers: tauri::State<'_, crate::whisper::SpeechWorkers>,
) -> Result<tauri::ipc::Response, String> {
    if text.is_empty() || text.chars().count() > 1200 {
        return Err("This reply is too long to speak.".into());
    }
    // Only fixed app feedback is eligible. Session titles and arbitrary speech
    // never enter a cache. At most three short PCM buffers live in memory.
    static STANDARD: OnceLock<Mutex<std::collections::HashMap<String, Vec<u8>>>> = OnceLock::new();
    let cache = STANDARD.get_or_init(Mutex::default);
    let reusable = matches!(
        text.as_str(),
        "Opening VS Code." | "Opening Downloads." | "Opening the session in its provider."
    );
    if reusable {
        if let Some(bytes) = cache
            .lock()
            .map_err(|_| "Local voice unavailable.")?
            .get(&text)
            .cloned()
        {
            return Ok(tauri::ipc::Response::new(bytes));
        }
    }
    let bytes = workers.synthesize(speech_worker(&app, "serve-replies")?, &text)?;
    if reusable && bytes.len() < 512 * 1024 {
        cache
            .lock()
            .map_err(|_| "Local voice unavailable.")?
            .insert(text, bytes.clone());
    }
    Ok(tauri::ipc::Response::new(bytes))
}
