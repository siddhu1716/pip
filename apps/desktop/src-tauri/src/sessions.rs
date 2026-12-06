use pip_core::sessions::{Index, Observation, Source};
use serde::Serialize;
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::Mutex,
    time::Duration,
};
use tauri::State;

pub struct Sessions {
    index: Index,
    library: std::sync::Arc<pip_core::Library>,
    profile: PathBuf,
    reader: PathBuf,
    scan: Mutex<()>,
    watches: Mutex<crate::provider_watch::Watches>,
    cached: Mutex<HashMap<String, Value>>,
    notices: Mutex<HashMap<String, String>>,
    usage: Mutex<Usage>,
}
/// One Codex usage window: how much is used and when it resets.
#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct Limit {
    label: String,
    used_percent: f64,
    resets_at: i64,
    window_minutes: i64,
}
#[derive(Default)]
struct Usage {
    asked: i64,
    limits: Vec<Limit>,
}
/// Codex is asked for its limits at most this often.
const LIMITS_EVERY: i64 = 300;

impl Usage {
    fn due(&self, now: i64) -> bool {
        now - self.asked >= LIMITS_EVERY || now < self.asked
    }
}

/// Only well-formed windows from the reader reach the Desk.
fn limits_from(value: &Value) -> Vec<Limit> {
    value
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|item| {
            let label = item["label"].as_str()?.trim();
            let used = item["used_percent"].as_f64().filter(|p| p.is_finite())?;
            let resets_at = item["resets_at"].as_i64().unwrap_or(0);
            let window = item["window_minutes"].as_i64().unwrap_or(0);
            (!label.is_empty() && label.len() <= 40).then(|| Limit {
                label: label.into(),
                used_percent: used.clamp(0.0, 1000.0),
                resets_at: if (0..=253_402_300_799).contains(&resets_at) { resets_at } else { 0 },
                window_minutes: if (0..=525_600).contains(&window) { window } else { 0 },
            })
        })
        .take(4)
        .collect()
}

fn unix_now() -> i64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}
#[derive(Serialize)]
pub struct Snapshot {
    enabled: Vec<Source>,
    hooks: Vec<Source>,
    rows: Vec<Observation>,
    notices: Vec<String>,
    /// Codex usage windows, while Codex sessions are enabled.
    limits: Vec<Limit>,
    /// Paired phones can answer Claude Code's permission prompts.
    approvals: bool,
    available: bool,
    mac_voice: bool,
    local_chat: bool,
    whisper_available: bool,
}

impl Sessions {
    pub fn new(
        profile: &Path,
        resources: &Path,
        library: std::sync::Arc<pip_core::Library>,
    ) -> Result<Self, String> {
        let index = Index::open(profile).map_err(|e| e.to_string())?;
        Ok(Self {
            index,
            library,
            profile: profile.to_owned(),
            reader: resources.join("providers/python.exe"),
            scan: Mutex::default(),
            watches: Mutex::default(),
            cached: Mutex::default(),
            notices: Mutex::default(),
            usage: Mutex::default(),
        })
    }
    fn snapshot(&self) -> Result<Snapshot, String> {
        let notes = self.notices.lock().map_err(|_| "Reopen Pip.")?;
        let enabled = self.index.enabled().map_err(|e| e.to_string())?;
        let limits = if enabled.contains(&Source::Codex) {
            self.usage.lock().map_err(|_| "Reopen Pip.")?.limits.clone()
        } else {
            Vec::new()
        };
        let notices = enabled
            .iter()
            .filter_map(|s| {
                notes
                    .get(s.name())
                    .filter(|m| !m.is_empty())
                    .map(|m| format!("{} · {}", s.name(), m))
            })
            .collect();
        Ok(Snapshot {
            enabled,
            hooks: self.index.hooks().map_err(|e| e.to_string())?,
            rows: self.index.rows().map_err(|e| e.to_string())?,
            notices,
            limits,
            approvals: self.index.approvals_on().map_err(|e| e.to_string())?,
            available: cfg!(windows),
            mac_voice: cfg!(target_os = "macos"),
            local_chat: true,
            whisper_available: super::whisper::installed(),
        })
    }
    fn update(&self, source: Source) -> Result<String, String> {
        let key = source.name();
        let prev = self
            .cached
            .lock()
            .map_err(|_| "Reopen Pip.")?
            .get(key)
            .cloned()
            .unwrap_or(json!({}));
        let now = unix_now();
        let ask = source == Source::Codex && self.usage.lock().map_err(|_| "Reopen Pip.")?.due(now);
        let data = serde_json::to_vec(&json!({"source":source,"previous":prev,"limits":ask}))
            .map_err(|_| "Invalid metadata")?;
        let mut cmd = Command::new(&self.reader);
        cmd.arg("-I").arg(self.reader.with_file_name("reader.py"));
        // Always launch from the installed bundle, independent of the user's project.
        if let Some(dir) = self.reader.parent() {
            cmd.current_dir(dir);
        }
        let output = run_child(cmd, data, Duration::from_secs(40))?;
        let message: Value = serde_json::from_slice(&output)
            .map_err(|_| "The provider returned unreadable metadata.")?;
        if ask {
            let mut usage = self.usage.lock().map_err(|_| "Reopen Pip.")?;
            usage.asked = now;
            // A read that failed keeps the last windows; the Desk hides any that have since reset.
            if message.get("limits").is_some() {
                usage.limits = limits_from(&message["limits"]);
            }
        }
        let records = message["rows"]
            .as_array()
            .ok_or("The provider could not read session metadata.")?;
        let mut rows = Vec::with_capacity(records.len());
        let mut cached = serde_json::Map::new();
        for record in records {
            let row: Observation = serde_json::from_value(record.clone())
                .map_err(|_| "The provider returned invalid metadata.")?;
            if record.get("signature").is_some() {
                cached.insert(row.id.clone(), record.clone());
            }
            rows.push(row);
        }
        let provider = match source {
            Source::Claude => Some("Claude"),
            Source::Copilot => Some("Copilot"),
            _ => None,
        };
        if let Some(provider) = provider {
            for (label, project, id) in self
                .library
                .legacy_cli_links(provider)
                .map_err(|e| e.to_string())?
            {
                if let Some(found) = rows.iter_mut().find(|r| {
                    r.id == id
                        || (r.project.eq_ignore_ascii_case(&project)
                            && r.title.eq_ignore_ascii_case(&id))
                }) {
                    found.title = label;
                } else {
                    rows.push(Observation {
                        source,
                        id,
                        title: label,
                        project,
                        status: pip_core::sessions::Status::Unknown,
                        at: 0,
                        editor_scheme: None,
                        also_seen_in: None,
                    });
                }
            }
        }
        self.index
            .replace(source, &rows)
            .map_err(|e| e.to_string())?;
        self.cached
            .lock()
            .map_err(|_| "Reopen Pip.")?
            .insert(key.into(), Value::Object(cached));
        Ok(message["notice"].as_str().unwrap_or("").to_string())
    }
    fn configure_hooks(&self, source: Source, enabled: bool) -> Result<(), String> {
        if source == Source::Codex {
            return Err("Codex uses its app-server status.".into());
        }
        let enrolled = self.index.hooks().map_err(|e| e.to_string())?;
        if enrolled.contains(&source) == enabled {
            return Ok(());
        }
        if enabled
            && !self
                .index
                .enabled()
                .map_err(|e| e.to_string())?
                .contains(&source)
        {
            return Err("Enable discovery first.".into());
        }
        let family = if source == Source::Claude {
            "claude"
        } else {
            "copilot"
        };
        let shared = enrolled
            .iter()
            .any(|s| *s != source && matches!(s, Source::Copilot | Source::VsCode));
        if family == "claude" || !shared {
            self.helper(json!({"mode":"hooks","family":family,"profile":self.profile,"enabled":enabled}))?;
        }
        if source == Source::Claude && !enabled && self.index.approvals_on().unwrap_or(true) {
            // Phone approvals rely on these events to withdraw requests.
            self.index.set_approvals(false).map_err(|e| e.to_string())?;
            self.helper(json!({"mode":"approvals","profile":self.profile,"enabled":false}))?;
        }
        self.index
            .set_hook(source, enabled)
            .map_err(|e| e.to_string())
    }
    fn configure_approvals(&self, enabled: bool) -> Result<(), String> {
        if !enabled {
            // Off takes effect at once, even if Claude Code's settings can't be changed now.
            self.index.set_approvals(false).map_err(|e| e.to_string())?;
            return self.helper(json!({"mode":"approvals","profile":self.profile,"enabled":false}));
        }
        if !self
            .index
            .enabled()
            .map_err(|e| e.to_string())?
            .contains(&Source::Claude)
        {
            return Err("Enable Claude Code first.".into());
        }
        self.configure_hooks(Source::Claude, true)?;
        self.helper(json!({"mode":"approvals","profile":self.profile,"enabled":true}))?;
        self.index.set_approvals(true).map_err(|e| e.to_string())
    }
    /// Changes provider settings through the bundled helper.
    fn helper(&self, request: Value) -> Result<(), String> {
        let mut cmd = Command::new(&self.reader);
        cmd.arg("-I").arg(self.reader.with_file_name("reader.py"));
        let data = serde_json::to_vec(&request).map_err(|_| "Invalid profile")?;
        run_child(cmd, data, Duration::from_secs(8)).map(|_| ())
    }
}
pub fn run_child(mut cmd: Command, data: Vec<u8>, timeout: Duration) -> Result<Vec<u8>, String> {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "The local helper is unavailable. Check the Pip installation.")?;
    let mut input = child.stdin.take().ok_or("Missing input pipe.")?;
    let output = child.stdout.take().ok_or("Missing output pipe.")?;
    // Drain both directions concurrently so a busy provider cannot block the deadline.
    let writer = std::thread::spawn(move || input.write_all(&data));
    let reader = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        output
            .take(32 * 1024 * 1024 + 1)
            .read_to_end(&mut bytes)
            .map(|_| bytes)
    });
    let success = wait_for_helper(&mut child, timeout);
    if !success {
        return Err(
            "The local provider did not return an observation. Previous results are retained."
                .into(),
        );
    }
    writer
        .join()
        .map_err(|_| "The provider stopped reading.")?
        .map_err(|_| "The provider stopped reading.")?;
    let bytes = reader
        .join()
        .map_err(|_| "The provider disconnected.")?
        .map_err(|_| "The provider disconnected.")?;
    if bytes.len() > 32 * 1024 * 1024 {
        return Err("Too many records in one provider response.".into());
    }
    Ok(bytes)
}

#[cfg(windows)]
fn wait_for_helper(child: &mut std::process::Child, timeout: Duration) -> bool {
    use std::os::windows::io::AsRawHandle;
    #[link(name = "kernel32")]
    extern "system" {
        fn WaitForSingleObject(handle: *mut std::ffi::c_void, milliseconds: u32) -> u32;
    }
    let millis = timeout.as_millis().min(u128::from(u32::MAX - 1)) as u32;
    // Child owns this process handle throughout the wait. A signalled process has exited.
    let signalled = unsafe { WaitForSingleObject(child.as_raw_handle(), millis) } == 0;
    if !signalled {
        let _ = child.kill();
    }
    child.wait().is_ok_and(|exit| signalled && exit.success())
}

#[cfg(not(windows))]
fn wait_for_helper(child: &mut std::process::Child, timeout: Duration) -> bool {
    let start = std::time::Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(exit)) => return exit.success(),
            Ok(None) if start.elapsed() < timeout => std::thread::sleep(Duration::from_millis(15)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return false;
            }
        }
    }
}

#[tauri::command(async)]
pub fn session_state(state: State<'_, Sessions>) -> Result<Snapshot, String> {
    state.snapshot()
}

#[tauri::command(async)]
pub fn enable_session_hooks(
    state: State<'_, Sessions>,
    source: Source,
    enabled: bool,
) -> Result<Snapshot, String> {
    let _guard = state.scan.lock().map_err(|_| "Reopen Pip.")?;
    state.configure_hooks(source, enabled)?;
    state.snapshot()
}
#[tauri::command(async)]
pub fn enable_phone_approvals(
    state: State<'_, Sessions>,
    enabled: bool,
) -> Result<Snapshot, String> {
    let _guard = state.scan.lock().map_err(|_| "Reopen Pip.")?;
    state.configure_approvals(enabled)?;
    state.snapshot()
}
#[tauri::command(async)]
pub fn enable_session_source(
    state: State<'_, Sessions>,
    source: Source,
    enabled: bool,
) -> Result<Snapshot, String> {
    if !cfg!(windows) {
        return Err("Windows session discovery is available on Windows.".into());
    }
    let _scan = state.scan.lock().map_err(|_| "Reopen Pip.")?;
    state
        .watches
        .lock()
        .map_err(|_| "Reopen Pip.")?
        .forget(source);
    if !enabled && source != Source::Codex {
        // Revocation must still stop collection if provider configuration is locked.
        let _ = state.configure_hooks(source, false);
    }
    state
        .index
        .enable(source, enabled)
        .map_err(|e| e.to_string())?;
    state
        .cached
        .lock()
        .map_err(|_| "Reopen Pip.")?
        .remove(source.name());
    state
        .notices
        .lock()
        .map_err(|_| "Reopen Pip.")?
        .remove(source.name());
    if source == Source::Codex {
        // Turning Codex off forgets its usage; turning it on asks again.
        *state.usage.lock().map_err(|_| "Reopen Pip.")? = Usage::default();
    }
    state.snapshot()
}
#[tauri::command(async)]
pub fn refresh_sessions(
    state: State<'_, Sessions>,
    force: Option<bool>,
) -> Result<Snapshot, String> {
    let Ok(_scan) = state.scan.try_lock() else {
        return state.snapshot();
    };
    let mut enabled = state.index.enabled().map_err(|e| e.to_string())?;
    {
        let mut watches = state.watches.lock().map_err(|_| "Reopen Pip.")?;
        enabled.retain(|source| watches.due(*source, force.unwrap_or(false)));
    }
    std::thread::scope(|scope| {
        for source in enabled {
            let state = &state;
            scope.spawn(move || {
                let notice = state.update(source).unwrap_or_else(|e| {
                    if let Ok(mut watches) = state.watches.lock() {
                        watches.retry(source);
                    }
                    e
                });
                if let Ok(mut notes) = state.notices.lock() {
                    notes.insert(source.name().into(), notice);
                }
            });
        }
    });
    state.snapshot()
}
#[tauri::command(async)]
pub fn open_session_project(
    state: State<'_, Sessions>,
    source: Source,
    id: String,
) -> Result<String, String> {
    let row = state
        .index
        .source_row(source, &id)
        .map_err(|e| e.to_string())?
        .ok_or("Choose a session first.")?;
    super::windows::open_project(&row.project)
}

#[tauri::command(async)]
pub fn reopen_session(
    state: State<'_, Sessions>,
    source: Source,
    id: String,
) -> Result<String, String> {
    let row = state
        .index
        .source_row(source, &id)
        .map_err(|e| e.to_string())?
        .ok_or("Refresh sessions and choose again.")?;
    super::windows::reopen(&row)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn codex_is_asked_for_its_limits_at_most_every_five_minutes() {
        let mut usage = Usage::default();
        assert!(usage.due(1_800_000_000));
        usage.asked = 1_800_000_000;
        assert!(!usage.due(1_800_000_000 + LIMITS_EVERY - 1));
        assert!(usage.due(1_800_000_000 + LIMITS_EVERY));
        // A clock set back doesn't silence the limits until it catches up.
        assert!(usage.due(1_700_000_000));
    }

    #[test]
    fn only_well_formed_limit_windows_reach_the_desk() {
        let value = json!([
            {"label": "5-hour", "used_percent": 82.5, "resets_at": 1_800_003_600, "window_minutes": 300},
            {"label": "Weekly", "used_percent": 5000.0, "resets_at": -1, "window_minutes": 99_999_999},
            {"label": "", "used_percent": 10.0},
            {"label": "No number", "used_percent": "lots"},
            {"label": "x".repeat(41), "used_percent": 10.0},
            "not a window"
        ]);
        assert_eq!(
            limits_from(&value),
            vec![
                Limit { label: "5-hour".into(), used_percent: 82.5, resets_at: 1_800_003_600, window_minutes: 300 },
                Limit { label: "Weekly".into(), used_percent: 1000.0, resets_at: 0, window_minutes: 0 },
            ]
        );
        assert!(limits_from(&json!({"label": "not a list"})).is_empty());
    }

    /// Runs Pip's real Claude Code hook against the Desk's own index, as Claude Code would.
    #[cfg(windows)]
    #[test]
    fn claude_code_receives_the_answer_given_on_a_phone() {
        let manifest = Path::new(env!("CARGO_MANIFEST_DIR"));
        let python = manifest.join("generated/pip-session-reader/python.exe");
        let script = manifest.join("../provider/session_hooks.py");
        let home = tempfile::tempdir().unwrap();
        let index = Index::open(home.path()).unwrap();
        index.enable(Source::Claude, true).unwrap();
        index.set_hook(Source::Claude, true).unwrap();
        index.set_approvals(true).unwrap();
        let ask = || {
            let mut hook = Command::new(&python)
                .arg("-I")
                .arg(&script)
                .args(["--approve", "claude"])
                .arg(home.path())
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()
                .unwrap();
            let payload = json!({
                "session_id": "00000000-0000-4000-8000-000000000001",
                "cwd": "C:\\work\\pip",
                "hook_event_name": "PermissionRequest",
                "tool_name": "Bash",
                "tool_input": {"command": "cargo test -p pip-link"}
            });
            hook.stdin.take().unwrap().write_all(payload.to_string().as_bytes()).unwrap();
            hook
        };
        let answer = |hook: std::process::Child| {
            let done = hook.wait_with_output().unwrap();
            assert!(done.status.success());
            String::from_utf8(done.stdout).unwrap()
        };

        // No phone has asked yet, so Claude Code asks in the terminal straight away.
        assert_eq!(answer(ask()), "");

        for (allow, expected) in [
            (true, json!({"behavior": "allow"})),
            (false, json!({"behavior": "deny", "message": "Denied from Pip on your phone.", "interrupt": false})),
        ] {
            index.waiting(unix_now()).unwrap();
            let hook = ask();
            let request = (0..100)
                .find_map(|_| {
                    std::thread::sleep(Duration::from_millis(50));
                    index.waiting(unix_now()).unwrap().unwrap().pop()
                })
                .expect("The hook didn't reach the Desk.");
            assert_eq!(
                (request.project.as_str(), request.tool.as_str(), request.detail.as_str()),
                ("pip", "Bash", "cargo test -p pip-link")
            );
            assert!(index.answer(&request.id, allow, unix_now()).unwrap());
            let output: Value = serde_json::from_str(&answer(hook)).unwrap();
            assert_eq!(
                output,
                json!({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": expected}})
            );
        }
    }
}