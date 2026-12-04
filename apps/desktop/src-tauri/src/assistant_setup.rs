use keyring::{Entry, Error};
use reqwest::{redirect::Policy, Client};
use serde::Serialize;
use serde_json::{json, Value};
use std::{process::Command, time::Duration};

fn credential() -> Result<Entry, String> {
    Entry::new("Pip Desk", "openai-api-key")
        .map_err(|_| "Open the credential store on this computer and try again.".into())
}

const VAULT_ERROR: &str = "Pip could not access your system credential store.";

#[tauri::command(async)]
pub fn cloud_connected() -> Result<bool, String> {
    match credential()?.get_password() {
        Ok(_) => Ok(true),
        Err(Error::NoEntry) => Ok(false),
        Err(_) => Err(VAULT_ERROR.into()),
    }
}

#[tauri::command(async)]
pub fn save_cloud_key(key: String) -> Result<(), String> {
    let key = key.trim();
    if !key.starts_with("sk-")
        || !(12..=1024).contains(&key.len())
        || !key.bytes().all(|c| c.is_ascii_graphic())
    {
        return Err("Enter your personal OpenAI API key.".into());
    }
    credential()?
        .set_password(key)
        .map_err(|_| VAULT_ERROR.into())
}

#[tauri::command(async)]
pub fn forget_cloud_key() -> Result<(), String> {
    match credential()?.delete_credential() {
        Ok(()) | Err(Error::NoEntry) => Ok(()),
        Err(_) => Err(VAULT_ERROR.into()),
    }
}

pub(crate) async fn bounded_json(mut response: reqwest::Response) -> Result<Value, String> {
    let mut data = Vec::new();
    while let Some(chunk) = response
        .chunk()
        .await
        .map_err(|_| "The reply was interrupted.")?
    {
        if data.len() + chunk.len() > 65536 {
            return Err("The reply exceeded Pip’s response limit.".into());
        }
        data.extend_from_slice(&chunk);
    }
    serde_json::from_slice(&data).map_err(|_| "The model returned an invalid reply.".into())
}

#[tauri::command]
pub async fn answer_cloud_question(question: String) -> Result<String, String> {
    let question = question.trim();
    if question.is_empty() || question.chars().count() > 3000 {
        return Err("Ask a question of up to 3,000 characters.".into());
    }
    let key = tauri::async_runtime::spawn_blocking(|| {
        credential()?.get_password().map_err(|e| match e {
            Error::NoEntry => "Connect your own OpenAI key in Set up Pip.".to_owned(),
            _ => VAULT_ERROR.to_owned(),
        })
    })
    .await
    .map_err(|_| VAULT_ERROR)??;
    static CLIENT: std::sync::OnceLock<Client> = std::sync::OnceLock::new();
    let client = if let Some(client) = CLIENT.get() {
        client
    } else {
        let client = Client::builder()
            .https_only(true)
            .redirect(Policy::none())
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(30))
            .build()
            .map_err(|_| "Could not start a secure provider connection.")?;
        CLIENT.get_or_init(|| client)
    };
    let response = client.post("https://api.openai.com/v1/chat/completions").bearer_auth(key)
        .json(&json!({"model":"gpt-4.1-mini","max_tokens":180,"messages":[
            {"role":"system","content":"Answer briefly in the user's language. You can answer questions. You have no access to their computer, memories or apps."},
            {"role":"user","content":question}
        ]})).send().await.map_err(|_| "Could not reach OpenAI. Check your connection.")?;
    match response.status().as_u16() {
        200 => (),
        401 | 403 => return Err("OpenAI declined this key or its access to the model.".into()),
        429 => return Err("OpenAI reported a rate or account quota limit.".into()),
        _ => return Err("OpenAI could not answer this question.".into()),
    }
    bounded_json(response).await?["choices"][0]["message"]["content"]
        .as_str()
        .map(str::trim)
        .filter(|s| !s.is_empty() && s.chars().count() <= 4000)
        .map(str::to_owned)
        .ok_or_else(|| "OpenAI returned no usable answer.".into())
}

#[derive(Serialize)]
pub struct Device {
    system: &'static str,
    architecture: &'static str,
    memory_gib: Option<u64>,
    local_model_ready: bool,
    sample_ms: Option<u64>,
}

fn installed_ram() -> Option<u64> {
    #[cfg(windows)]
    let cmd = {
        let dir = std::path::PathBuf::from(std::env::var_os("SystemRoot")?);
        let mut cmd = Command::new(dir.join("System32/WindowsPowerShell/v1.0/powershell.exe"));
        cmd.args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory",
        ]);
        cmd
    };
    #[cfg(target_os = "macos")]
    let cmd = {
        let mut cmd = Command::new("/usr/sbin/sysctl");
        cmd.args(["-n", "hw.memsize"]);
        cmd
    };
    #[cfg(any(windows, target_os = "macos"))]
    {
        let bytes = crate::sessions::run_child(cmd, vec![], Duration::from_secs(5)).ok()?;
        let ram = std::str::from_utf8(&bytes)
            .ok()?
            .trim()
            .parse::<u64>()
            .ok()?;
        return Some((ram + (1 << 29)) >> 30);
    }
    #[allow(unreachable_code)]
    None
}

#[tauri::command]
pub async fn check_device() -> Result<Device, String> {
    let ram = tauri::async_runtime::spawn_blocking(installed_ram);
    let client = Client::builder()
        .no_proxy()
        .redirect(Policy::none())
        .timeout(Duration::from_secs(2))
        .build()
        .map_err(|_| "Could not check the local model.")?;
    let ready = match client.get("http://127.0.0.1:8097/v1/models").send().await {
        Ok(r) if r.status().is_success() => bounded_json(r)
            .await
            .ok()
            .and_then(|v| v["data"].as_array().map(|a| !a.is_empty()))
            .unwrap_or(false),
        _ => false,
    };
    let sample_ms = if ready {
        let started = std::time::Instant::now();
        let response=client.post("http://127.0.0.1:8097/v1/chat/completions")
            .timeout(Duration::from_secs(8)).json(&json!({"model":"pip-local","max_tokens":4,"temperature":0,
            "chat_template_kwargs":{"enable_thinking":false},"messages":[{"role":"user","content":"Reply with OK."}]})).send().await;
        match response {
            Ok(r) if r.status().is_success() => bounded_json(r)
                .await
                .ok()
                .filter(|v| {
                    v["choices"][0]["message"]["content"]
                        .as_str()
                        .is_some_and(|s| !s.trim().is_empty())
                })
                .map(|_| started.elapsed().as_millis() as u64),
            _ => None,
        }
    } else {
        None
    };
    Ok(Device {
        system: std::env::consts::OS,
        architecture: std::env::consts::ARCH,
        memory_gib: ram.await.ok().flatten(),
        local_model_ready: ready,
        sample_ms,
    })
}

#[cfg(all(test, windows))]
mod tests {
    #[test]
    fn credential_manager_round_trip_on_a_disposable_entry() {
        let entry =
            keyring::Entry::new("Pip Desk test", &uuid::Uuid::new_v4().to_string()).unwrap();
        entry.set_password("synthetic-credential").unwrap();
        assert_eq!(entry.get_password().unwrap(), "synthetic-credential");
        entry.delete_credential().unwrap();
        assert!(matches!(entry.get_password(), Err(keyring::Error::NoEntry)));
    }
}
