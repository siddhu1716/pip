use crate::sessions::run_child;
use pip_core::sessions::{Observation, Source};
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
    let normalized = name.to_lowercase();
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
                .filter(|app| {
                    app.name.eq_ignore_ascii_case(name)
                        || (normalized == "visual studio code"
                            && (app
                                .name
                                .eq_ignore_ascii_case("Microsoft Visual Studio Code")
                                || app.id.eq_ignore_ascii_case("Microsoft.VisualStudioCode")))
                })
                .collect();
            let matches = if matches.is_empty() {
                apps.iter()
                    .filter(|a| {
                        name.len() >= 3
                            && a.name
                                .to_lowercase()
                                .split_whitespace()
                                .any(|w| w == normalized)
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
/// A personal folder Pip opens by name on both systems.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Folder {
    Downloads,
    Desktop,
    Documents,
    Pictures,
    Music,
    Videos,
}

impl Folder {
    fn spoken(name: &str) -> Option<Self> {
        Some(match name.to_lowercase().as_str() {
            "downloads" => Self::Downloads,
            "desktop" => Self::Desktop,
            "documents" => Self::Documents,
            "pictures" => Self::Pictures,
            "music" => Self::Music,
            "videos" | "movies" => Self::Videos,
            _ => return None,
        })
    }
    /// The name Pip says and the folder's registered shell name on Windows.
    fn windows(self) -> (&'static str, &'static str) {
        match self {
            Self::Downloads => ("Downloads", "Downloads"),
            Self::Desktop => ("Desktop", "Desktop"),
            Self::Documents => ("Documents", "Personal"),
            Self::Pictures => ("Pictures", "My Pictures"),
            Self::Music => ("Music", "My Music"),
            Self::Videos => ("Videos", "My Video"),
        }
    }
    /// The folder's name in the Mac home folder, which Pip also says.
    fn mac(self) -> &'static str {
        match self {
            Self::Downloads => "Downloads",
            Self::Desktop => "Desktop",
            Self::Documents => "Documents",
            Self::Pictures => "Pictures",
            Self::Music => "Music",
            Self::Videos => "Movies",
        }
    }
}

fn names_editor(name: &str) -> bool {
    matches!(
        name.to_lowercase().as_str(),
        "vs code"
            | "v s code"
            | "v. s. code"
            | "v.s. code"
            | "vs. code"
            | "vscode"
            | "visual studio code"
            | "code"
    )
}

#[tauri::command(async)]
pub fn launch_app(app: tauri::AppHandle, name: String) -> Result<String, String> {
    let name = name.trim();
    if name.is_empty() || name.len() > 100 || name.chars().any(char::is_control) {
        return Err("Say an app or folder name.".into());
    }
    let folder = Folder::spoken(name);
    if cfg!(target_os = "macos") {
        if name.starts_with('-') || name.contains(['/', '\\', ':']) {
            return Err("Say an installed app name.".into());
        }
        let mut cmd = Command::new("/usr/bin/open");
        let opening = if let Some(folder) = folder {
            cmd.arg(
                PathBuf::from(env::var_os("HOME").ok_or("Home folder unavailable.")?)
                    .join(folder.mac()),
            );
            folder.mac()
        } else if names_editor(name) {
            cmd.arg("-a").arg("Visual Studio Code");
            "VS Code"
        } else {
            cmd.arg("-a").arg(name);
            name
        };
        return run_child(cmd, vec![], Duration::from_secs(6))
            .map(|_| format!("Opening {opening}."))
            .map_err(|_| format!("I couldn’t open {name} on this Mac."));
    }
    if !cfg!(windows) {
        return Err("App launching requires Windows or macOS.".into());
    }
    if names_editor(name) {
        let Some(executable) = editor() else {
            return launch_named("Visual Studio Code", &app);
        };
        Command::new(executable)
            .spawn()
            .map_err(|_| "Windows couldn’t open VS Code.")?;
        return Ok("Opening VS Code.".into());
    }
    if let Some(folder) = folder {
        let (display, shell) = folder.windows();
        Command::new(system("../explorer.exe")?)
            .arg(format!("shell:{shell}"))
            .spawn()
            .map_err(|_| "Windows couldn’t open the folder.")?;
        return Ok(format!("Opening {display}."));
    }
    launch_named(name, &app)
}

#[cfg(test)]
mod launch_tests {
    use super::*;
    const FOLDERS: [Folder; 6] = [
        Folder::Downloads,
        Folder::Desktop,
        Folder::Documents,
        Folder::Pictures,
        Folder::Music,
        Folder::Videos,
    ];

    #[test]
    fn the_same_words_open_the_same_places_on_both_systems() {
        for spoken in ["Videos", "movies"] {
            assert_eq!(Folder::spoken(spoken), Some(Folder::Videos));
        }
        assert_eq!(Folder::Videos.mac(), "Movies");
        assert_eq!(Folder::Videos.windows().0, "Videos");
        assert_eq!(Folder::spoken("Steam"), None);
        for spoken in [
            "VS Code",
            "v.s. code",
            "V. S. Code",
            "visual studio code",
            "code",
        ] {
            assert!(names_editor(spoken), "{spoken}");
        }
        for folder in FOLDERS {
            assert_eq!(Folder::spoken(folder.mac()), Some(folder));
            assert_eq!(Folder::spoken(folder.windows().0), Some(folder));
        }
    }

    #[cfg(windows)]
    #[test]
    fn every_named_folder_resolves_in_the_windows_shell() {
        let names = FOLDERS.map(|folder| folder.windows().1);
        let script = format!(
            "$shell = New-Object -ComObject Shell.Application; {}",
            names
                .map(|name| format!("[bool]$shell.NameSpace('shell:{name}')"))
                .join("; ")
        );
        let output = powershell(&script).unwrap().output().unwrap();
        let resolved = String::from_utf8_lossy(&output.stdout);
        assert_eq!(
            resolved.split_whitespace().collect::<Vec<_>>(),
            ["True"; 6],
            "{names:?}"
        );
    }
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

#[derive(Deserialize)]
struct ClaudeRuntime {
    #[serde(rename = "sessionId")]
    session: Option<String>,
    cwd: String,
    kind: String,
    id: Option<String>,
}

fn claude_reopen_args(
    roster: &[ClaudeRuntime],
    id: &str,
    project: &Path,
) -> Result<Vec<String>, String> {
    if let Some(runtime) = roster.iter().find(|r| r.session.as_deref() == Some(id)) {
        if runtime.kind == "background" {
            if let Some(job) = runtime.id.as_deref().filter(|s| {
                s.as_bytes().first().is_some_and(u8::is_ascii_alphanumeric)
                    && s.len() <= 64
                    && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
            }) {
                return Ok(vec!["attach".into(), job.into()]);
            }
        }
        return Err("This session is already open in its Claude terminal.".into());
    }
    if roster
        .iter()
        .any(|r| r.session.is_none() && r.cwd.eq_ignore_ascii_case(&project.to_string_lossy()))
    {
        return Err("Claude has a live session in this project without a session ID. Use its existing terminal.".into());
    }
    Ok(vec!["--resume".into(), id.into()])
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
        pip_platform::open_editor_session(project, &id, row.editor_scheme.as_deref())?;
    } else {
        let project = local_project(&row.project)
            .ok_or("The session’s original project folder is unavailable.")?;
        let exe = match row.source {
            Source::Claude => "claude.exe",
            Source::Copilot => "copilot.exe",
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
        let args = if row.source == Source::Claude {
            let mut probe = Command::new(&binary);
            probe.current_dir(project).args(["agents", "--json"]);
            let unavailable = "Claude could not verify which terminal owns this session.";
            let bytes =
                run_child(probe, vec![], Duration::from_secs(5)).map_err(|_| unavailable)?;
            let roster: Vec<ClaudeRuntime> =
                serde_json::from_slice(&bytes).map_err(|_| unavailable)?;
            claude_reopen_args(&roster, &id, project)?
        } else {
            vec!["--resume".to_owned(), id]
        };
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

#[cfg(test)]
mod reopen_tests {
    use super::*;
    #[test]
    fn active_claude_session_uses_its_background_job_or_original_terminal() {
        let dir = Path::new("C:/work");
        let mut entry = ClaudeRuntime {
            session: Some("session".into()),
            cwd: "C:/work".into(),
            kind: "background".into(),
            id: Some("abc123".into()),
        };
        assert_eq!(
            claude_reopen_args(std::slice::from_ref(&entry), "session", dir).unwrap(),
            ["attach", "abc123"]
        );
        entry.kind = "interactive".into();
        assert!(claude_reopen_args(std::slice::from_ref(&entry), "session", dir).is_err());
        entry.session = None;
        assert!(claude_reopen_args(&[entry], "session", dir).is_err());
        assert_eq!(
            claude_reopen_args(&[], "session", dir).unwrap(),
            ["--resume", "session"]
        );
    }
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

fn mac_voice(app: &tauri::AppHandle) -> Result<Command, String> {
    use tauri::Manager;
    Ok(Command::new(
        app.path()
            .resource_dir()
            .map_err(|_| "Speech resources unavailable.")?
            .join("providers/mac-voice"),
    ))
}
#[tauri::command(async)]
pub fn speech_languages(app: tauri::AppHandle) -> Result<Vec<String>, String> {
    let cmd = if cfg!(target_os = "macos") {
        let mut cmd = mac_voice(&app)?;
        cmd.arg("--languages");
        cmd
    } else {
        speech_worker(&app, "languages")?
    };
    let data = run_child(cmd, vec![], Duration::from_secs(15))?;
    Ok(String::from_utf8_lossy(&data)
        .lines()
        .map(str::trim)
        .filter(|s| valid_locale(s))
        .map(str::to_owned)
        .collect())
}
fn valid_locale(s: &str) -> bool {
    !s.is_empty() && s.len() <= 36 && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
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
    let locale = request
        .headers()
        .get("x-pip-language")
        .and_then(|h| h.to_str().ok())
        .unwrap_or("auto");
    if !valid_locale(locale) {
        return Err("Select a speech language.".into());
    }
    if cfg!(target_os = "macos") {
        if wav.len() < 46
            || &wav[12..16] != b"fmt "
            || &wav[36..40] != b"data"
            || wav[22..24] != 1u16.to_le_bytes()
            || wav[24..28] != 16000u32.to_le_bytes()
            || wav[34..36] != 16u16.to_le_bytes()
        {
            return Err("Record mono 16 kHz audio.".into());
        }
        let mut cmd = mac_voice(&app)?;
        cmd.args(["--pcm-language", locale]);
        let bytes = run_child(cmd, wav[44..].to_vec(), Duration::from_secs(45)).map_err(|_| {
            "Allow Speech Recognition and select an installed on-device language in macOS."
        })?;
        let text = String::from_utf8_lossy(&bytes).trim().to_owned();
        return if text.is_empty() {
            Err("No speech recognized.".into())
        } else {
            Ok(text)
        };
    }
    if locale == "auto"
        && request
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
    let mut recognizer = speech_worker(&app, "recognize")?;
    recognizer.arg(locale);
    let bytes = run_child(recognizer, wav.clone(), Duration::from_secs(12))?;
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
