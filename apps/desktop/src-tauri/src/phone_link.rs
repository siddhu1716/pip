//! Runs the phone receiver (phone_link.py) while receiving from phones is on, and relays
//! pairing requests to it, one JSON object per line.
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, State};

const STOPPED: &str = "Pip's phone receiver stopped. Turn receiving off and on again.";
const REPLY: Duration = Duration::from_secs(30);

struct Receiver {
    child: Child,
    input: Option<ChildStdin>,
    replies: mpsc::Receiver<String>,
    address: String,
}

impl Receiver {
    fn spawn(mut command: Command) -> Result<(Self, Value), String> {
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "Pip couldn't start receiving from phones on this computer.".to_owned())?;
        let input = child.stdin.take();
        let output = child.stdout.take().ok_or(STOPPED)?;
        let (lines, replies) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else { break };
                if lines.send(line).is_err() {
                    break;
                }
            }
        });
        let mut receiver = Self {
            child,
            input,
            replies,
            address: String::new(),
        };
        let ready = receiver.reply()?;
        receiver.address = ready["url"].as_str().unwrap_or_default().to_owned();
        Ok((receiver, ready))
    }

    fn reply(&mut self) -> Result<Value, String> {
        let line = self.replies.recv_timeout(REPLY).map_err(|_| STOPPED)?;
        let reply: Value = serde_json::from_str(&line).map_err(|_| STOPPED)?;
        match reply["error"].as_str() {
            Some(error) => Err(error.to_owned()),
            None => Ok(reply),
        }
    }

    fn ask(&mut self, request: Value) -> Result<Value, String> {
        let input = self.input.as_mut().ok_or(STOPPED)?;
        writeln!(input, "{request}")
            .and_then(|_| input.flush())
            .map_err(|_| STOPPED)?;
        self.reply()
    }

    fn running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }
}

impl Drop for Receiver {
    /// Closing its input stops the receiver. Stop it forcibly only if it doesn't exit.
    fn drop(&mut self) {
        self.input.take();
        let deadline = Instant::now() + Duration::from_secs(10);
        while self.running() && Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Default)]
pub struct PhoneLink(Mutex<Option<Receiver>>);

#[derive(Serialize, Deserialize)]
pub struct Phone {
    id: String,
    name: String,
    paired: i64,
}

#[derive(Serialize)]
pub struct LinkState {
    receiving: bool,
    address: String,
    phones: Vec<Phone>,
}

#[derive(Serialize, Deserialize)]
pub struct Invite {
    link: String,
    expires: i64,
}

fn state(receiver: &Receiver, reply: &Value) -> LinkState {
    LinkState {
        receiving: true,
        address: receiver.address.clone(),
        phones: serde_json::from_value(reply["devices"].clone()).unwrap_or_default(),
    }
}

fn off() -> LinkState {
    LinkState {
        receiving: false,
        address: String::new(),
        phones: vec![],
    }
}

/// Runs a request on the receiver and forgets a receiver that has stopped.
fn with_receiver<T>(
    link: &PhoneLink,
    request: impl FnOnce(&mut Receiver) -> Result<T, String>,
) -> Result<T, String> {
    let mut current = link.0.lock().map_err(|_| STOPPED)?;
    let receiver = current
        .as_mut()
        .ok_or("Turn on receiving from phones first.")?;
    let result = request(receiver);
    if result.is_err() && !receiver.running() {
        *current = None;
    }
    result
}

fn command(app: &AppHandle) -> Result<Command, String> {
    let unavailable = "Pip's phone receiver isn't installed with this copy of Pip Desk.";
    let resources = app.path().resource_dir().map_err(|_| unavailable)?;
    let profile = app
        .path()
        .app_data_dir()
        .map_err(|_| unavailable)?
        .join("phone-inbox");
    let folder = resources.join("phone");
    let bundled = resources.join("providers").join("python.exe");
    let mut command = if bundled.is_file() {
        let mut command = Command::new(bundled);
        command.arg("-I");
        command
    } else {
        Command::new(python()?)
    };
    command
        .current_dir(&folder)
        .arg(folder.join("phone_link.py"))
        .arg("--profile")
        .arg(profile);
    Ok(command)
}

/// The Windows installer bundles Python. A Mac needs Python 3.12 from python.org or Homebrew.
fn python() -> Result<PathBuf, String> {
    if cfg!(target_os = "macos") {
        return [
            "/opt/homebrew/bin/python3.12",
            "/usr/local/bin/python3.12",
            "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12",
        ]
        .into_iter()
        .map(PathBuf::from)
        .find(|path| path.is_file())
        .ok_or_else(|| {
            "Install Python 3.12 from python.org to receive from phones on this Mac.".to_owned()
        });
    }
    Ok(PathBuf::from(if cfg!(windows) {
        "python"
    } else {
        "python3"
    }))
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
        let Ok((receiver, _)) = command(&app).and_then(Receiver::spawn) else {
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
    let mut current = link.0.lock().map_err(|_| STOPPED)?;
    let Some(receiver) = current.as_mut() else {
        return Ok(off());
    };
    match receiver.ask(json!({ "devices": true })) {
        Ok(reply) => Ok(state(receiver, &reply)),
        Err(_) if !receiver.running() => {
            *current = None;
            Ok(off())
        }
        Err(error) => Err(error),
    }
}

#[tauri::command(async)]
pub fn set_phone_link(
    app: AppHandle,
    link: State<'_, PhoneLink>,
    receiving: bool,
) -> Result<LinkState, String> {
    let mut current = link.0.lock().map_err(|_| STOPPED)?;
    *current = None;
    if !receiving {
        remember(&app, false);
        return Ok(off());
    }
    let (receiver, ready) = Receiver::spawn(command(&app)?)?;
    let started = state(&receiver, &ready);
    *current = Some(receiver);
    remember(&app, true);
    Ok(started)
}

#[tauri::command(async)]
pub fn pair_phone(link: State<'_, PhoneLink>) -> Result<Invite, String> {
    with_receiver(&link, |receiver| {
        let reply = receiver.ask(json!({ "invite": "Phone" }))?;
        serde_json::from_value(reply["invite"].clone()).map_err(|_| STOPPED.to_owned())
    })
}

#[tauri::command(async)]
pub fn remove_phone(link: State<'_, PhoneLink>, id: String) -> Result<LinkState, String> {
    with_receiver(&link, |receiver| {
        let reply = receiver.ask(json!({ "revoke": id }))?;
        Ok(state(receiver, &reply))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fake(script: &str) -> Command {
        let mut command = Command::new(if cfg!(windows) { "python" } else { "python3" });
        command.arg("-c").arg(script);
        command
    }

    #[test]
    fn the_desk_relays_requests_and_closing_the_input_stops_the_receiver() {
        let (mut receiver, ready) = Receiver::spawn(fake(
            r#"
import json, sys
print(json.dumps({"ready": True, "url": "https://192.168.1.20:47634", "devices": []}), flush=True)
for line in sys.stdin:
    request = json.loads(line)
    if "invite" in request:
        print(json.dumps({"invite": {"link": "pip://pair?c=one", "expires": 1}}), flush=True)
    else:
        print(json.dumps({"error": "This laptop already has three paired phones."}), flush=True)
"#,
        ))
        .unwrap();
        assert_eq!(receiver.address, "https://192.168.1.20:47634");
        assert!(state(&receiver, &ready).phones.is_empty());
        let invite = receiver.ask(json!({ "invite": "Phone" })).unwrap();
        assert_eq!(invite["invite"]["link"], "pip://pair?c=one");
        assert_eq!(
            receiver.ask(json!({ "revoke": "x" })).unwrap_err(),
            "This laptop already has three paired phones."
        );
        assert!(receiver.running());
        let started = Instant::now();
        drop(receiver);
        assert!(
            started.elapsed() < Duration::from_secs(5),
            "the receiver kept running after its input closed"
        );
    }

    #[test]
    fn a_receiver_that_cannot_start_reports_why() {
        let failed = Receiver::spawn(fake(
            r#"print('{"error": "Pip couldn\'t receive on 192.168.1.20:47634."}', flush=True)"#,
        ));
        assert_eq!(
            failed.err().unwrap(),
            "Pip couldn't receive on 192.168.1.20:47634."
        );
    }
}
