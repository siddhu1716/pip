//! LearnKit, an optional local memory plugin that learns the steps Pip takes for a request
//! (https://github.com/siddhu1716/LearnKit, Apache-2.0, installed separately).
//!
//! Pip Desk acts as a LearnKit host. It reports a finished request through LearnKit's plugin
//! hooks and recalls learned procedures through LearnKit's read-only MCP server, which stays
//! running so a recall takes milliseconds. Nothing runs until the owner turns LearnKit on in
//! Settings. LearnKit runs offline here. Pip's own library and the Supermemory connections in
//! Pip for Windows are unchanged.
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver, SyncSender};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

const SETTINGS: &str = "memory-plugins.json";

/// How to start LearnKit: its program, plus any arguments that go before Pip's.
#[derive(Clone, Debug)]
pub struct Launcher {
    program: PathBuf,
    prefix: Vec<String>,
    env: Vec<(String, PathBuf)>,
}

impl Launcher {
    fn command(&self) -> Command {
        let mut command = Command::new(&self.program);
        command
            .args(&self.prefix)
            .envs(self.env.iter().map(|(name, value)| (name, value)))
            // LearnKit stays on this computer: no model downloads and no provider keys.
            .env("LEARNKIT_OFFLINE", "1")
            .env("HF_HUB_OFFLINE", "1")
            .env("TRANSFORMERS_OFFLINE", "1")
            .env_remove("ANTHROPIC_API_KEY")
            .env_remove("OPENAI_API_KEY")
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            // CREATE_NO_WINDOW, so no console flashes over the Desk, and BELOW_NORMAL_PRIORITY_CLASS,
            // so LearnKit's slow start never competes with Pip or the local model.
            command.creation_flags(0x0800_0000 | 0x0000_4000);
        }
        command
    }
}

/// Finds `learnkit` where pipx, uv or Homebrew install it. An app opened from the desktop may
/// not inherit the shell's PATH.
fn find() -> Option<Launcher> {
    let name = if cfg!(windows) {
        "learnkit.exe"
    } else {
        "learnkit"
    };
    let mut folders: Vec<PathBuf> = std::env::var_os("PATH")
        .map(|path| std::env::split_paths(&path).collect())
        .unwrap_or_default();
    if let Some(home) = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }) {
        folders.push(PathBuf::from(home).join(".local").join("bin"));
    }
    if !cfg!(windows) {
        folders.extend(["/opt/homebrew/bin", "/usr/local/bin"].map(PathBuf::from));
    }
    folders
        .into_iter()
        .map(|folder| folder.join(name))
        .find(|path| path.is_file())
        .map(|program| Launcher {
            program,
            prefix: Vec::new(),
            env: Vec::new(),
        })
}

/// One thing Pip did for a request. Arguments never include message text.
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Step {
    tool: String,
    args: Value,
    ok: bool,
    result: String,
}

#[derive(Debug)]
pub struct Routine {
    task: String,
    steps: Vec<Step>,
    reply: String,
}

impl Routine {
    pub fn new(task: String, steps: Vec<Step>, reply: String) -> Result<Self, String> {
        let short = |text: &str, limit: usize| text.chars().count() <= limit;
        let valid = !task.trim().is_empty()
            && short(&task, 300)
            && short(&reply, 500)
            && (1..=12).contains(&steps.len())
            && steps.iter().all(|step| {
                (1..=40).contains(&step.tool.len())
                    && step
                        .tool
                        .bytes()
                        .all(|c| c.is_ascii_lowercase() || c == b'_')
                    && short(&step.result, 300)
                    && step.args.to_string().len() <= 1024
            });
        if !valid {
            return Err("Pip couldn't record that request.".into());
        }
        Ok(Self { task, steps, reply })
    }
}

fn hook(launcher: &Launcher, event: &str, payload: &Value) -> Result<(), String> {
    let failed = |_| "LearnKit couldn't record that request.".to_owned();
    let mut child = launcher
        .command()
        .args(["plugin", "hook", event, "--host", "pip-desk"])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .spawn()
        .map_err(failed)?;
    if let Some(mut input) = child.stdin.take() {
        input
            .write_all(payload.to_string().as_bytes())
            .map_err(failed)?;
    }
    let deadline = Instant::now() + Duration::from_secs(60);
    loop {
        match child.try_wait().map_err(failed)? {
            Some(status) if status.success() => return Ok(()),
            Some(_) => return Err("LearnKit couldn't record that request.".into()),
            None if Instant::now() > deadline => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("LearnKit took too long to record that request.".into());
            }
            None => std::thread::sleep(Duration::from_millis(40)),
        }
    }
}

/// Reports a finished request the way a coding agent's hooks do: the prompt, each step, then stop.
pub fn record(launcher: &Launcher, routine: &Routine) -> Result<(), String> {
    let session = format!("pip-desk-{}", uuid::Uuid::new_v4());
    hook(
        launcher,
        "UserPromptSubmit",
        &json!({"session_id": session, "prompt": routine.task}),
    )?;
    for step in &routine.steps {
        let event = if step.ok {
            "PostToolUse"
        } else {
            "PostToolUseFailure"
        };
        hook(
            launcher,
            event,
            &json!({"session_id": session, "tool_name": step.tool, "tool_input": step.args,
                    "tool_response": step.result, "is_error": !step.ok}),
        )?;
    }
    hook(
        launcher,
        "Stop",
        &json!({"session_id": session, "last_assistant_message": routine.reply}),
    )
}

/// A client for LearnKit's read-only MCP server: one JSON-RPC message per line over stdio.
struct Mcp {
    child: Child,
    input: ChildStdin,
    lines: Receiver<String>,
    next: u64,
}

impl Mcp {
    fn start(launcher: &Launcher) -> Result<Self, String> {
        let failed = |_| "LearnKit's memory server didn't start.".to_owned();
        let mut child = launcher
            .command()
            .arg("mcp")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(failed)?;
        let (Some(input), Some(output)) = (child.stdin.take(), child.stdout.take()) else {
            let _ = child.kill();
            return Err("LearnKit's memory server didn't start.".into());
        };
        let (send, lines) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else { break };
                if send.send(line).is_err() {
                    break;
                }
            }
        });
        let mut mcp = Self {
            child,
            input,
            lines,
            next: 0,
        };
        mcp.request(
            "initialize",
            json!({"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "pip-desk", "version": env!("CARGO_PKG_VERSION")}}),
            Duration::from_secs(120),
        )?;
        mcp.send(&json!({"jsonrpc": "2.0", "method": "notifications/initialized"}))?;
        // LearnKit's first answer can take a minute or more on a laptop. Pay that here, in the
        // background, rather than during someone's question. Later answers take milliseconds.
        let _ = mcp.tool(
            "learnkit_procedures",
            json!({"query": "", "limit": 1}),
            Duration::from_secs(300),
        );
        Ok(mcp)
    }

    /// Whether the server is still running. A late answer is skipped by its ID, so a slow
    /// server stays in use.
    fn alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    fn send(&mut self, message: &Value) -> Result<(), String> {
        writeln!(self.input, "{message}")
            .and_then(|_| self.input.flush())
            .map_err(|_| "LearnKit's memory server stopped.".to_owned())
    }

    fn request(&mut self, method: &str, params: Value, wait: Duration) -> Result<Value, String> {
        self.next += 1;
        let id = self.next;
        self.send(&json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params}))?;
        let deadline = Instant::now() + wait;
        loop {
            let left = deadline.saturating_duration_since(Instant::now());
            let line = self
                .lines
                .recv_timeout(left)
                .map_err(|_| "LearnKit didn't answer in time.".to_owned())?;
            let Ok(message) = serde_json::from_str::<Value>(&line) else {
                continue;
            };
            if message.get("id").and_then(Value::as_u64) != Some(id) {
                continue;
            }
            if message.get("error").is_some() {
                return Err("LearnKit couldn't answer.".into());
            }
            return Ok(message.get("result").cloned().unwrap_or(Value::Null));
        }
    }

    /// A tool's result as values. FastMCP sends a list as structured content or as one text per item.
    fn tool(&mut self, name: &str, arguments: Value, wait: Duration) -> Result<Vec<Value>, String> {
        let result = self.request(
            "tools/call",
            json!({"name": name, "arguments": arguments}),
            wait,
        )?;
        if result.get("isError").and_then(Value::as_bool) == Some(true) {
            return Err("LearnKit couldn't answer.".into());
        }
        if let Some(items) = result
            .pointer("/structuredContent/result")
            .and_then(Value::as_array)
        {
            return Ok(items.clone());
        }
        Ok(result
            .get("content")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(|content| content.get("text").and_then(Value::as_str))
            .flat_map(|text| match serde_json::from_str::<Value>(text) {
                Ok(Value::Array(items)) => items,
                Ok(item @ Value::Object(_)) => vec![item],
                _ => vec![Value::String(text.to_owned())],
            })
            .collect())
    }
}

impl Drop for Mcp {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// Only a learned procedure, briefly: the local model reads every word slowly.
fn brief(context: &str) -> Option<String> {
    const PRIMARY: &str = "--- PRIMARY PRESCRIPTIVE CONTEXT ---";
    let rest = &context[context.find(PRIMARY)? + PRIMARY.len()..];
    let end = ["--- ADDITIONAL GUIDELINES ---", "=== End Context ==="]
        .iter()
        .filter_map(|marker| rest.find(marker))
        .min()
        .unwrap_or(rest.len());
    let block = rest[..end].trim();
    block
        .starts_with("SKILL")
        .then(|| block.chars().take(600).collect())
}

/// A routine LearnKit has learned, for Settings.
#[derive(Debug, PartialEq, Serialize)]
pub struct Learned {
    trigger: String,
    steps: Vec<String>,
    uses: u64,
}

fn learned(item: &Value) -> Option<Learned> {
    let trigger = item
        .get("trigger")
        .and_then(Value::as_str)
        .or_else(|| item.get("task_type").and_then(Value::as_str))?;
    // LearnKit labels triggers "Tasks like: start work". Settings shows the request.
    let trigger = trigger.strip_prefix("Tasks like: ").unwrap_or(trigger);
    let steps = item
        .get("tool_sequence")?
        .as_array()?
        .iter()
        .filter_map(|step| {
            step.as_str()
                .or_else(|| step.get("tool").and_then(Value::as_str))
                .map(str::to_owned)
        })
        .collect();
    Some(Learned {
        trigger: trigger.to_owned(),
        steps,
        uses: item.get("reuse_count").and_then(Value::as_u64).unwrap_or(0),
    })
}

#[derive(Default)]
struct State {
    enabled: bool,
    launcher: Option<Launcher>,
    recorder: Option<SyncSender<Routine>>,
    mcp: Option<Mcp>,
    starting: bool,
}

pub struct Memory {
    settings: PathBuf,
    state: Arc<Mutex<State>>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Plugins {
    learnkit_found: bool,
    learnkit_enabled: bool,
    learnkit_location: Option<String>,
}

impl Memory {
    pub fn open(profile: &Path) -> Self {
        Self::with(profile, find())
    }

    fn with(profile: &Path, launcher: Option<Launcher>) -> Self {
        let settings = profile.join(SETTINGS);
        let enabled = std::fs::read(&settings)
            .ok()
            .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).ok())
            .and_then(|value| value.get("learnkit").and_then(Value::as_bool))
            .unwrap_or(false);
        let memory = Self {
            settings,
            state: Arc::new(Mutex::new(State {
                enabled,
                launcher,
                ..State::default()
            })),
        };
        if enabled {
            memory.warm();
        }
        memory
    }

    fn held(&self) -> Result<MutexGuard<'_, State>, String> {
        self.state
            .lock()
            .map_err(|_| "Reopen Pip to use memory plugins.".to_owned())
    }

    pub fn plugins(&self, look_again: bool) -> Result<Plugins, String> {
        let mut state = self.held()?;
        if look_again || state.launcher.is_none() {
            state.launcher = find().or(state.launcher.take());
        }
        Ok(Plugins {
            learnkit_found: state.launcher.is_some(),
            learnkit_enabled: state.enabled,
            learnkit_location: state
                .launcher
                .as_ref()
                .map(|launcher| launcher.program.display().to_string()),
        })
    }

    pub fn set_learnkit(&self, enabled: bool) -> Result<Plugins, String> {
        {
            let mut state = self.held()?;
            if enabled && state.launcher.is_none() {
                return Err("Install LearnKit first, then check again.".into());
            }
            std::fs::write(&self.settings, json!({ "learnkit": enabled }).to_string())
                .map_err(|_| "Pip couldn't save this setting.".to_owned())?;
            state.enabled = enabled;
            if !enabled {
                state.recorder = None;
                state.mcp = None;
            }
        }
        if enabled {
            self.warm();
        }
        self.plugins(false)
    }

    /// Queues a finished request for LearnKit. Recording never delays Pip.
    pub fn learn(&self, routine: Routine) -> Result<(), String> {
        let mut state = self.held()?;
        let Some(launcher) = state.launcher.clone().filter(|_| state.enabled) else {
            return Ok(());
        };
        let recorder = state.recorder.get_or_insert_with(|| {
            let (send, receive) = mpsc::sync_channel::<Routine>(16);
            std::thread::spawn(move || {
                for routine in receive {
                    let _ = record(&launcher, &routine);
                }
            });
            send
        });
        // A full queue drops this request rather than waiting.
        let _ = recorder.try_send(routine);
        Ok(())
    }

    /// Starts LearnKit's memory server in the background, if it isn't running.
    fn warm(&self) {
        let launcher = {
            let Ok(mut state) = self.state.lock() else {
                return;
            };
            if !state.enabled || state.mcp.is_some() || state.starting {
                return;
            }
            let Some(launcher) = state.launcher.clone() else {
                return;
            };
            state.starting = true;
            launcher
        };
        let shared = Arc::clone(&self.state);
        std::thread::spawn(move || {
            let started = Mcp::start(&launcher).ok();
            if let Ok(mut state) = shared.lock() {
                state.starting = false;
                if state.enabled {
                    state.mcp = started;
                }
            }
        });
    }

    fn ask(&self, name: &str, arguments: Value, wait: Duration) -> Option<Vec<Value>> {
        let mut state = self.state.lock().ok()?;
        if !state.enabled {
            return None;
        }
        let Some(mcp) = state.mcp.as_mut() else {
            drop(state);
            self.warm();
            return None;
        };
        match mcp.tool(name, arguments, wait) {
            Ok(values) => Some(values),
            Err(_) => {
                // A slow server stays in use; one that stopped is started again next time.
                if !mcp.alive() {
                    state.mcp = None;
                }
                None
            }
        }
    }

    /// A learned procedure that fits the question, or nothing within the time allowed.
    pub fn recall(&self, question: &str) -> Option<String> {
        let values = self.ask(
            "learnkit_context",
            json!({ "task": question }),
            Duration::from_millis(1500),
        )?;
        values.iter().filter_map(Value::as_str).find_map(brief)
    }

    pub fn routines(&self) -> Result<Vec<Learned>, String> {
        let values = self
            .ask(
                "learnkit_procedures",
                json!({"query": "", "limit": 6}),
                Duration::from_secs(10),
            )
            .ok_or("LearnKit is starting. Try again in a moment.")?;
        Ok(values.iter().filter_map(learned).collect())
    }
}

#[tauri::command]
pub fn memory_plugins(memory: tauri::State<'_, Memory>) -> Result<Plugins, String> {
    memory.plugins(true)
}

#[tauri::command]
pub fn set_learnkit(memory: tauri::State<'_, Memory>, enabled: bool) -> Result<Plugins, String> {
    memory.set_learnkit(enabled)
}

#[tauri::command]
pub fn learn_routine(
    memory: tauri::State<'_, Memory>,
    task: String,
    steps: Vec<Step>,
    reply: String,
) -> Result<(), String> {
    memory.learn(Routine::new(task, steps, reply)?)
}

#[tauri::command(async)]
pub fn learned_routines(memory: tauri::State<'_, Memory>) -> Result<Vec<Learned>, String> {
    memory.routines()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fake(log: &Path) -> Option<Launcher> {
        let python = if cfg!(windows) { "python" } else { "python3" };
        if Command::new(python).arg("--version").output().is_err() {
            eprintln!("Skipping: Python runs the stand-in for LearnKit.");
            return None;
        }
        let script = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/fake_learnkit.py");
        Some(Launcher {
            program: PathBuf::from(python),
            prefix: vec![script.display().to_string(), log.display().to_string()],
            env: Vec::new(),
        })
    }

    #[test]
    #[ignore = "needs LearnKit: set PIP_REAL_LEARNKIT to its learnkit executable"]
    fn the_real_learnkit_learns_a_reported_request_and_recalls_it() {
        let program = std::env::var_os("PIP_REAL_LEARNKIT").expect("PIP_REAL_LEARNKIT");
        let sandbox = tempfile::tempdir().unwrap();
        let launcher = Launcher {
            program: program.into(),
            prefix: Vec::new(),
            env: vec![
                ("LEARNKIT_DB_PATH".into(), sandbox.path().join("memory.db")),
                ("LEARNKIT_PLUGIN_DIR".into(), sandbox.path().join("plugin")),
            ],
        };
        let started = Instant::now();
        // LearnKit learns procedures that succeeded, so every step here succeeds.
        let succeeded: Vec<Step> = steps()
            .into_iter()
            .map(|step| Step { ok: true, ..step })
            .collect();
        for _ in 0..3 {
            let routine = Routine::new(
                "start work".into(),
                succeeded.clone(),
                "Opening VS Code.".into(),
            );
            record(&launcher, &routine.unwrap()).unwrap();
        }
        eprintln!("recorded three requests in {:?}", started.elapsed());
        let started = Instant::now();
        let mut mcp = Mcp::start(&launcher).unwrap();
        eprintln!("memory server ready in {:?}", started.elapsed());
        let started = Instant::now();
        let procedures = mcp
            .tool(
                "learnkit_procedures",
                json!({"query": "", "limit": 6}),
                Duration::from_secs(30),
            )
            .unwrap();
        eprintln!(
            "procedures in {:?}: {procedures:#}",
            started.elapsed(),
            procedures = json!(procedures)
        );
        let learned: Vec<Learned> = procedures.iter().filter_map(learned).collect();
        assert!(
            learned
                .iter()
                .any(|routine| routine.steps.contains(&"launch_app".to_owned())),
            "{learned:?}"
        );
        let started = Instant::now();
        let context = mcp
            .tool(
                "learnkit_context",
                json!({"task": "start work"}),
                Duration::from_secs(30),
            )
            .unwrap();
        eprintln!("context in {:?}: {context:?}", started.elapsed());
        let recalled = context.iter().filter_map(Value::as_str).find_map(brief);
        assert!(
            recalled.is_some_and(|text| text.contains("launch_app")),
            "{context:?}"
        );
    }

    fn steps() -> Vec<Step> {
        vec![
            Step {
                tool: "launch_app".into(),
                args: json!({"name": "code"}),
                ok: true,
                result: "Opening VS Code.".into(),
            },
            Step {
                tool: "open_focus".into(),
                args: json!({}),
                ok: false,
                result: "Focus unavailable.".into(),
            },
        ]
    }

    #[test]
    fn a_request_is_reported_as_its_prompt_each_step_and_a_stop() {
        let sandbox = tempfile::tempdir().unwrap();
        let log = sandbox.path().join("hooks.jsonl");
        let Some(mut launcher) = fake(&log) else {
            return;
        };
        // Keys in the owner's environment never reach LearnKit.
        launcher.env = vec![
            ("ANTHROPIC_API_KEY".into(), "sk-test".into()),
            ("OPENAI_API_KEY".into(), "sk-test".into()),
        ];
        let routine =
            Routine::new("start work".into(), steps(), "Opening VS Code.".into()).unwrap();
        record(&launcher, &routine).unwrap();
        let events: Vec<Value> = std::fs::read_to_string(&log)
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        let names: Vec<_> = events
            .iter()
            .map(|e| e["event"].as_str().unwrap())
            .collect();
        assert_eq!(
            names,
            [
                "UserPromptSubmit",
                "PostToolUse",
                "PostToolUseFailure",
                "Stop"
            ]
        );
        assert!(events.iter().all(|e| e["host"] == "pip-desk"
            && e["offline"] == json!(["1", "1", "1"])
            && e["keys"] == json!([])));
        let session = &events[0]["payload"]["session_id"];
        assert!(events
            .iter()
            .all(|e| &e["payload"]["session_id"] == session));
        assert_eq!(events[0]["payload"]["prompt"], "start work");
        assert_eq!(events[1]["payload"]["tool_input"], json!({"name": "code"}));
        assert_eq!(events[2]["payload"]["is_error"], true);
        assert_eq!(
            events[3]["payload"]["last_assistant_message"],
            "Opening VS Code."
        );
    }

    #[test]
    fn recall_keeps_only_the_learned_procedure_and_settings_list_routines() {
        let sandbox = tempfile::tempdir().unwrap();
        let Some(launcher) = fake(&sandbox.path().join("hooks.jsonl")) else {
            return;
        };
        std::fs::write(sandbox.path().join(SETTINGS), r#"{"learnkit":true}"#).unwrap();
        let memory = Memory::with(sandbox.path(), Some(launcher));
        let deadline = Instant::now() + Duration::from_secs(30);
        while memory.state.lock().unwrap().mcp.is_none() {
            assert!(Instant::now() < deadline, "the memory server never started");
            std::thread::sleep(Duration::from_millis(50));
        }
        let recalled = memory.recall("start work").unwrap();
        assert!(recalled.starts_with("SKILL — start work"));
        assert!(recalled.contains("launch_app({'name': 'code'})"));
        assert!(!recalled.contains("System note") && !recalled.contains("ADDITIONAL"));
        assert_eq!(memory.recall("water the plants"), None);
        assert_eq!(
            memory.routines().unwrap(),
            vec![Learned {
                trigger: "start work".into(),
                steps: vec!["launch_app".into(), "open_focus".into()],
                uses: 3
            }]
        );
        // A slow answer is skipped, but the server stays up and the next recall still works.
        assert_eq!(memory.recall("a slow question about work"), None);
        assert!(memory.state.lock().unwrap().mcp.is_some());
        std::thread::sleep(Duration::from_secs(2));
        assert!(memory.recall("start work").is_some());
    }

    #[test]
    fn nothing_is_recorded_or_recalled_until_learnkit_is_turned_on() {
        let sandbox = tempfile::tempdir().unwrap();
        let log = sandbox.path().join("hooks.jsonl");
        let Some(launcher) = fake(&log) else { return };
        let memory = Memory::with(sandbox.path(), Some(launcher));
        let routine = Routine::new("start work".into(), steps(), String::new()).unwrap();
        memory.learn(routine).unwrap();
        assert_eq!(memory.recall("start work"), None);
        std::thread::sleep(Duration::from_millis(300));
        assert!(!log.exists());
        assert!(memory.state.lock().unwrap().mcp.is_none());
        assert!(memory.plugins(false).unwrap().learnkit_found);
        assert!(!sandbox.path().join(SETTINGS).exists());
    }

    #[test]
    fn a_request_with_message_text_or_odd_steps_is_refused() {
        let step = |tool: &str| Step {
            tool: tool.into(),
            args: json!({}),
            ok: true,
            result: String::new(),
        };
        assert!(Routine::new("x".into(), vec![step("Launch App")], String::new()).is_err());
        assert!(Routine::new("x".into(), vec![], String::new()).is_err());
        assert!(Routine::new(" ".into(), vec![step("launch_app")], String::new()).is_err());
        assert!(Routine::new("x".into(), vec![step("launch_app"); 13], String::new()).is_err());
        assert!(Routine::new("x".into(), vec![step("launch_app")], String::new()).is_ok());
    }
}
