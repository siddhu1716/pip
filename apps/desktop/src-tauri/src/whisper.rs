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
type Job = (Vec<u8>, mpsc::SyncSender<Result<String, String>>);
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
pub struct Whisper(Mutex<Option<Worker>>);
impl Worker {
    fn start(dir: &Path) -> Result<Self, String> {
        let mut command = Command::new(dir.join("python.exe"));
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .current_dir(dir)
            .arg("-I")
            .arg(dir.join("command_stt.py"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "The local speech worker is unavailable.")?;
        let mut input = child.stdin.take().ok_or("Speech input unavailable.")?;
        let mut output = child.stdout.take().ok_or("Speech output unavailable.")?;
        let (jobs, receiver) = mpsc::channel::<Job>();
        std::thread::spawn(move || {
            for (wav, reply) in receiver {
                let read = || -> std::io::Result<String> {
                    input.write_all(&(wav.len() as u32).to_le_bytes())?;
                    input.write_all(&wav)?;
                    input.flush()?;
                    let mut header = [0; 4];
                    output.read_exact(&mut header)?;
                    let n = u32::from_le_bytes(header) as usize;
                    if n > 8192 {
                        return Err(std::io::Error::other("Invalid speech response"));
                    }
                    let mut text = vec![0; n];
                    output.read_exact(&mut text)?;
                    String::from_utf8(text).map_err(std::io::Error::other)
                };
                let mut read = read;
                let result = read()
                    .map_err(|_| "The verified English Whisper pack is unavailable.".to_owned());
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
impl Whisper {
    pub fn run(&self, dir: &Path, wav: &[u8]) -> Result<String, String> {
        let mut slot = self
            .0
            .lock()
            .map_err(|_| "Reopen Pip to use local speech.")?;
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
                None => slot.insert(Worker::start(dir)?),
            };
            let (answer, receive) = mpsc::sync_channel(1);
            let value = if worker.jobs.send((wav.to_owned(), answer)).is_err() {
                Err("Local speech worker stopped.".into())
            } else {
                receive
                    .recv_timeout(Duration::from_secs(12))
                    .unwrap_or_else(|_| Err("Local speech recognition timed out.".into()))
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
