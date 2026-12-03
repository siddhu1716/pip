use std::{
    io::{Read, Write},
    path::Path,
    process::{Child, Command, Stdio},
    sync::{mpsc, Mutex},
    time::Duration,
};
pub fn installed() -> bool {
    std::env::var_os("LOCALAPPDATA")
        .map(std::path::PathBuf::from)
        .is_some_and(|base| {
            let root = base.join("PipInference/whisper-tiny-en-d026532");
            [
                "tiny.en-encoder.int8.onnx",
                "tiny.en-decoder.int8.onnx",
                "tiny.en-tokens.txt",
            ]
            .iter()
            .all(|name| root.join(name).is_file())
        })
}
#[tauri::command]
pub async fn install_command_speech(app: tauri::AppHandle) -> Result<(), String> {
    use tauri::Manager;
    if !cfg!(windows) {
        return Err("English speech setup is available on Windows.".into());
    }
    let dir = app
        .path()
        .resource_dir()
        .map_err(|_| "Speech resources unavailable.")?
        .join("providers");
    tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = Command::new(dir.join("python.exe"));
        cmd.current_dir(&dir)
            .arg("-I")
            .arg(dir.join("command_stt.py"))
            .arg("--install");
        crate::sessions::run_child(cmd, vec![], Duration::from_secs(900))
            .map(|_| ())
            .map_err(|_| {
                "English speech setup did not finish. Check your connection and try again."
                    .to_owned()
            })
    })
    .await
    .map_err(|_| "English speech setup stopped.")?
}
type Job = (Vec<u8>, mpsc::SyncSender<Result<Vec<u8>, String>>);
struct Worker {
    child: Child,
    jobs: mpsc::Sender<Job>,
}
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
#[derive(Default)]
pub struct SpeechWorkers {
    recognition: Mutex<Option<Worker>>,
    replies: Mutex<Option<Worker>>,
}
impl Worker {
    fn start(command: &mut Command, limit: usize) -> Result<Self, String> {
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
            .map_err(|_| "The local speech worker is unavailable.")?;
        let mut input = child.stdin.take().ok_or("Speech input unavailable.")?;
        let mut output = child.stdout.take().ok_or("Speech output unavailable.")?;
        let (jobs, receiver) = mpsc::channel::<Job>();
        std::thread::spawn(move || {
            for (request, reply) in receiver {
                let mut exchange = || -> std::io::Result<Vec<u8>> {
                    input.write_all(&(request.len() as u32).to_le_bytes())?;
                    input.write_all(&request)?;
                    input.flush()?;
                    let mut header = [0; 4];
                    output.read_exact(&mut header)?;
                    let n = u32::from_le_bytes(header) as usize;
                    if n > limit {
                        return Err(std::io::Error::other("Invalid speech response"));
                    }
                    let mut response = vec![0; n];
                    output.read_exact(&mut response)?;
                    Ok(response)
                };
                let result =
                    exchange().map_err(|_| "The local speech worker disconnected.".to_owned());
                let failed = result.is_err();
                let _ = reply.send(result);
                if failed {
                    break;
                }
            }
        });
        Ok(Self { child, jobs })
    }
}
impl SpeechWorkers {
    pub fn transcribe(&self, dir: &Path, wav: &[u8]) -> Result<String, String> {
        let mut command = Command::new(dir.join("python.exe"));
        command
            .current_dir(dir)
            .arg("-I")
            .arg(dir.join("command_stt.py"));
        let bytes = Self::request(&self.recognition, &mut command, wav, 8192)?;
        String::from_utf8(bytes).map_err(|_| "Try speaking again.".to_owned())
    }

    pub fn synthesize(&self, mut command: Command, text: &str) -> Result<Vec<u8>, String> {
        Self::request(
            &self.replies,
            &mut command,
            text.as_bytes(),
            16 * 1024 * 1024,
        )
    }

    fn request(
        slot: &Mutex<Option<Worker>>,
        command: &mut Command,
        input: &[u8],
        limit: usize,
    ) -> Result<Vec<u8>, String> {
        let mut slot = slot.lock().map_err(|_| "Reopen Pip to use local speech.")?;
        if slot
            .as_mut()
            .is_some_and(|w| !matches!(w.child.try_wait(), Ok(None)))
        {
            slot.take();
        }
        let previous = slot.is_some();
        for attempt in 0..2 {
            let worker = match slot.as_mut() {
                Some(w) => w,
                None => slot.insert(Worker::start(command, limit)?),
            };
            let (answer, receive) = mpsc::sync_channel(1);
            let value = if worker.jobs.send((input.to_owned(), answer)).is_err() {
                Err("Local speech worker stopped.".into())
            } else {
                receive
                    .recv_timeout(Duration::from_secs(12))
                    .unwrap_or_else(|_| Err("Local speech timed out.".into()))
            };
            if value.is_ok() {
                return value;
            }
            slot.take();
            if !previous || attempt == 1 {
                return value;
            }
        }
        Err("Local speech worker unavailable.".into())
    }
}
