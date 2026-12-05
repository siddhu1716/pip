//! On-demand, read-only subjects from one explicitly connected Gmail inbox.
use crate::assistant_setup::bounded_json;
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use keyring::{Entry, Error};
use reqwest::{redirect::Policy, Client};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    io::{Read, Write},
    net::TcpListener,
    sync::Mutex,
    time::{Duration, Instant},
};
use tauri::{Url, WebviewWindow};
use tauri_plugin_dialog::DialogExt;
use uuid::Uuid;

const SCOPE: &str = "https://www.googleapis.com/auth/gmail.readonly";
const TOKEN: &str = "https://oauth2.googleapis.com/token";
const MAIL: &str = "https://gmail.googleapis.com/gmail/v1/users/me/messages";
const VAULT: &str = "Could not access the email connection in your system credential store.";
static REVISION: Mutex<u64> = Mutex::new(0);

#[derive(Serialize, Deserialize)]
struct DesktopClient {
    client_id: String,
    client_secret: String,
}
#[derive(Serialize, Deserialize)]
struct Grant {
    client: DesktopClient,
    refresh: String,
}

fn entry() -> Result<Entry, String> {
    Entry::new("Pip Desk", "gmail-briefing").map_err(|_| VAULT.into())
}
fn read_grant() -> Result<Option<Grant>, String> {
    match entry()?.get_password() {
        Ok(json) => serde_json::from_str(&json)
            .map(Some)
            .map_err(|_| "Reconnect Gmail to repair the saved connection.".into()),
        Err(Error::NoEntry) => Ok(None),
        Err(_) => Err(VAULT.into()),
    }
}
fn http() -> Result<Client, String> {
    Client::builder()
        .https_only(true)
        .redirect(Policy::none())
        .connect_timeout(Duration::from_secs(5))
        .timeout(Duration::from_secs(15))
        .build()
        .map_err(|_| "Could not connect securely to Google.".into())
}

fn client_config(window: WebviewWindow) -> Result<Option<DesktopClient>, String> {
    if let (Some(id), Some(secret)) = (
        option_env!("PIP_GOOGLE_CLIENT_ID"),
        option_env!("PIP_GOOGLE_CLIENT_SECRET"),
    ) {
        if !id.is_empty() && !secret.is_empty() {
            return Ok(Some(DesktopClient {
                client_id: id.into(),
                client_secret: secret.into(),
            }));
        }
    }
    let chosen = window
        .dialog()
        .file()
        .set_parent(&window)
        .set_title("Choose your Google OAuth Desktop client JSON")
        .add_filter("Google Desktop client", &["json"])
        .blocking_pick_file();
    let Some(path) = chosen else { return Ok(None) };
    let path = path
        .into_path()
        .map_err(|_| "Choose a local Google Desktop client JSON.")?;
    let file = std::fs::File::open(path).map_err(|_| "Could not open that client file.")?;
    if !file.metadata().is_ok_and(|m| m.is_file()) {
        return Err("Choose a Google Desktop client file.".into());
    }
    let mut text = String::new();
    file.take(32769)
        .read_to_string(&mut text)
        .map_err(|_| "Invalid Google Desktop client file.")?;
    if text.len() > 32768 {
        return Err("That client file is too large.".into());
    }
    #[derive(Deserialize)]
    struct Config {
        installed: DesktopClient,
    }
    let cfg: Config = serde_json::from_str(text.trim_start_matches('\u{feff}'))
        .map_err(|_| "Choose a Google OAuth Desktop client JSON.")?;
    let client = cfg.installed;
    if !client.client_id.ends_with(".apps.googleusercontent.com")
        || client.client_id.len() > 250
        || client.client_secret.trim().is_empty()
        || client.client_secret.len() > 500
    {
        return Err("Invalid Google Desktop client.".into());
    }
    Ok(Some(client))
}

fn returned_code(request: &str, state: &str) -> Option<Result<String, String>> {
    let mut line = request.lines().next()?.split_ascii_whitespace();
    if line.next()? != "GET" {
        return None;
    }
    let target = line.next()?;
    if !target.starts_with("/oauth2callback?") {
        return None;
    }
    let url = Url::parse(&format!("http://127.0.0.1{target}")).ok()?;
    let pairs: std::collections::HashMap<_, _> = url.query_pairs().collect();
    if pairs.get("state")?.as_ref() != state {
        return None;
    }
    if pairs.contains_key("error") {
        return Some(Err("Google sign-in was cancelled.".into()));
    }
    let code = pairs.get("code")?;
    if code.is_empty() || code.len() > 2048 {
        return None;
    }
    Some(Ok(code.to_string()))
}

fn authorize(client: &DesktopClient) -> Result<(String, String, String), String> {
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .map_err(|_| "Could not start the local Google sign-in callback.")?;
    listener
        .set_nonblocking(true)
        .map_err(|_| "Could not start sign-in.")?;
    let redirect = format!(
        "http://127.0.0.1:{}/oauth2callback",
        listener
            .local_addr()
            .map_err(|_| "Could not start sign-in.")?
            .port()
    );
    let state = Uuid::new_v4().simple().to_string();
    let verifier = format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple());
    let challenge = URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()));
    let mut url = Url::parse("https://accounts.google.com/o/oauth2/v2/auth").unwrap();
    url.query_pairs_mut().extend_pairs([
        ("client_id", client.client_id.as_str()),
        ("redirect_uri", &redirect),
        ("response_type", "code"),
        ("scope", SCOPE),
        ("access_type", "offline"),
        ("prompt", "consent"),
        ("state", &state),
        ("code_challenge", &challenge),
        ("code_challenge_method", "S256"),
    ]);
    pip_platform::open_saved_link(url.as_str())?;
    let deadline = Instant::now() + Duration::from_secs(150);
    while Instant::now() < deadline {
        let (mut stream, _) = match listener.accept() {
            Ok(s) => s,
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                std::thread::sleep(Duration::from_millis(80));
                continue;
            }
            Err(_) => return Err("The local sign-in callback stopped.".into()),
        };
        if stream
            .set_read_timeout(Some(Duration::from_secs(2)))
            .is_err()
        {
            continue;
        }
        let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
        let mut buf = [0; 4096];
        let mut n = 0;
        let request_deadline = Instant::now() + Duration::from_secs(2);
        while n < buf.len() && Instant::now() < request_deadline {
            match stream.read(&mut buf[n..]) {
                Ok(0) | Err(_) => break,
                Ok(len) => n += len,
            }
            if buf[..n].contains(&b'\n') {
                break;
            }
        }
        let code = std::str::from_utf8(&buf[..n])
            .ok()
            .and_then(|s| returned_code(s, &state));
        if let Some(code) = code {
            let _=stream.write_all(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\nConnection: close\r\n\r\nReturn to Pip to see your connection status.");
            return Ok((code?, verifier, redirect));
        }
        let _ = stream.write_all(b"HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n");
    }
    Err("Google sign-in timed out. Choose Connect Gmail to try again.".into())
}

async fn token(http: &Client, params: &[(&str, &str)]) -> Result<Value, String> {
    let response = http
        .post(TOKEN)
        .form(params)
        .send()
        .await
        .map_err(|_| "Could not reach Google sign-in.")?;
    if !response.status().is_success() {
        return Err(
            "Google declined the email connection. Reconnect Gmail and check access.".into(),
        );
    }
    bounded_json(response).await
}

#[tauri::command(async)]
pub fn gmail_connected() -> Result<bool, String> {
    Ok(read_grant()?.is_some())
}

#[tauri::command]
pub async fn connect_gmail(window: WebviewWindow) -> Result<bool, String> {
    let revision = {
        let mut rev = REVISION.lock().map_err(|_| VAULT)?;
        *rev += 1;
        *rev
    };
    let auth = tauri::async_runtime::spawn_blocking(move || -> Result<_, String> {
        let Some(client) = client_config(window)? else {
            return Ok(None);
        };
        let (code, verifier, redirect) = authorize(&client)?;
        Ok(Some((client, code, verifier, redirect)))
    })
    .await
    .map_err(|_| "Google sign-in stopped.")??;
    let Some((client, code, verifier, redirect)) = auth else {
        return Ok(false);
    };
    let grant = token(
        &http()?,
        &[
            ("client_id", &client.client_id),
            ("client_secret", &client.client_secret),
            ("code", &code),
            ("code_verifier", &verifier),
            ("redirect_uri", &redirect),
            ("grant_type", "authorization_code"),
        ],
    )
    .await?;
    if !grant["scope"]
        .as_str()
        .is_some_and(|s| s.split_whitespace().any(|word| word == SCOPE))
    {
        return Err("Read-only Gmail access was not granted.".into());
    }
    let refresh = grant["refresh_token"]
        .as_str()
        .filter(|s| !s.is_empty())
        .ok_or("Google did not grant offline access.")?
        .to_owned();
    tauri::async_runtime::spawn_blocking(move || {
        let rev = REVISION.lock().map_err(|_| VAULT)?;
        if *rev != revision {
            return Err("A newer email connection replaced this request.".into());
        }
        let data = serde_json::to_string(&Grant { client, refresh }).map_err(|_| VAULT)?;
        entry()?.set_password(&data).map_err(|_| VAULT.to_owned())?;
        Ok(true)
    })
    .await
    .map_err(|_| VAULT)?
}

#[tauri::command(async)]
pub fn forget_gmail() -> Result<(), String> {
    let mut rev = REVISION.lock().map_err(|_| VAULT)?;
    *rev += 1;
    match entry()?.delete_credential() {
        Ok(()) | Err(Error::NoEntry) => Ok(()),
        Err(_) => Err(VAULT.into()),
    }
}

async fn mail_json(request: reqwest::RequestBuilder) -> Result<Value, String> {
    let response = request.send().await.map_err(|_| "Could not reach Gmail.")?;
    if !response.status().is_success() {
        return Err("Gmail is unavailable. Check your connection and read-only consent.".into());
    }
    bounded_json(response).await
}

fn subject(item: &Value, start: i64, end: i64) -> Option<String> {
    let at = item["internalDate"]
        .as_str()?
        .parse::<i64>()
        .ok()?
        .div_euclid(1000);
    if at < start || at >= end {
        return None;
    }
    let value = item["payload"]["headers"]
        .as_array()?
        .iter()
        .find(|h| {
            h["name"]
                .as_str()
                .is_some_and(|s| s.eq_ignore_ascii_case("subject"))
        })
        .and_then(|h| h["value"].as_str())
        .unwrap_or("Untitled message");
    let text: String = value
        .chars()
        .filter(|c| !c.is_control())
        .take(120)
        .collect();
    Some(text)
}

#[tauri::command]
pub async fn gmail_brief(start: i64, end: i64) -> Result<Option<Vec<String>>, String> {
    if start < 1 || !matches!(end.checked_sub(start), Some(79200..=93600)) {
        return Err("Invalid email briefing period.".into());
    }
    let access = tauri::async_runtime::spawn_blocking(|| {
        let rev = REVISION.lock().map_err(|_| VAULT)?;
        Ok::<_, String>((*rev, read_grant()?))
    })
    .await
    .map_err(|_| VAULT)??;
    let (revision, Some(grant)) = access else {
        return Ok(None);
    };
    let http = http()?;
    let fresh = token(
        &http,
        &[
            ("client_id", &grant.client.client_id),
            ("client_secret", &grant.client.client_secret),
            ("refresh_token", &grant.refresh),
            ("grant_type", "refresh_token"),
        ],
    )
    .await?;
    let key = fresh["access_token"]
        .as_str()
        .ok_or("Reconnect Gmail to renew access.")?;
    let period = format!("in:inbox after:{} before:{end}", start - 1);
    let list = mail_json(http.get(MAIL).bearer_auth(key).query(&[
        ("q", period.as_str()),
        ("maxResults", "4"),
        ("fields", "messages/id"),
    ]))
    .await?;
    let mut items = vec![];
    for row in list["messages"].as_array().into_iter().flatten().take(4) {
        let Some(id) = row["id"].as_str().filter(|s| {
            !s.is_empty() && s.len() <= 128 && s.bytes().all(|b| b.is_ascii_alphanumeric())
        }) else {
            continue;
        };
        let item = mail_json(http.get(format!("{MAIL}/{id}")).bearer_auth(key).query(&[
            ("format", "metadata"),
            ("metadataHeaders", "Subject"),
            ("fields", "internalDate,payload/headers"),
        ]))
        .await?;
        if let Some(title) = subject(&item, start, end) {
            items.push(title);
        }
        if items.len() == 3 {
            break;
        }
    }
    if *REVISION.lock().map_err(|_| VAULT)? != revision {
        return Err("The email connection changed. Ask again.".into());
    }
    Ok(Some(items))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn callback_requires_our_path_and_random_state() {
        assert!(returned_code(
            "GET /oauth2callback?state=wrong&code=secret HTTP/1.1",
            "right"
        )
        .is_none());
        assert!(
            returned_code("GET /unrelated?state=right&code=secret HTTP/1.1", "right").is_none()
        );
        assert_eq!(
            returned_code(
                "GET /oauth2callback?state=right&code=test HTTP/1.1",
                "right"
            )
            .unwrap()
            .unwrap(),
            "test"
        );
        assert!(returned_code(
            "GET /oauth2callback?state=right&error=access_denied HTTP/1.1",
            "right"
        )
        .unwrap()
        .is_err());
    }
    #[test]
    fn only_a_subject_inside_the_requested_calendar_period_is_returned() {
        let message = serde_json::json!({"internalDate":"100000","payload":{"headers":[{"name":"Subject","value":"Talk tomorrow"}]},"snippet":"never included"});
        assert_eq!(
            subject(&message, 100, 200).as_deref(),
            Some("Talk tomorrow")
        );
        assert!(subject(&message, 0, 100).is_none());
    }
}
