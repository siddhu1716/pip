//! Optional read-only intent selection on the user's already installed loopback model.
use serde_json::{json, Value};
use std::sync::OnceLock;
use std::time::Duration;

#[tauri::command]
pub async fn classify_session_question(question: String) -> Result<String, String> {
    if question.trim().is_empty() || question.len() > 1000 {
        return Ok("other".into());
    }
    static CLIENT: OnceLock<reqwest::Client> = OnceLock::new();
    let client = if let Some(client) = CLIENT.get() {
        client
    } else {
        let http = reqwest::Client::builder()
            .no_proxy()
            .redirect(reqwest::redirect::Policy::none())
            .connect_timeout(Duration::from_millis(300))
            .timeout(Duration::from_secs(3))
            .build()
            .map_err(|_| "Local routing unavailable.")?;
        CLIENT.get_or_init(|| http)
    };
    let body = json!({"model":"pip-router","temperature":0,"max_tokens":1,"cache_prompt":true,
        "grammar":"root ::= \"A\" | \"B\" | \"C\"","chat_template_kwargs":{"enable_thinking":false},
        "messages":[{"role":"system","content":"Choose A when the person asks which coding agents need attention or approval. Choose B to list coding sessions. Choose C for all other messages, actions or general questions. Output one letter."},{"role":"user","content":question}]});
    let mut response = client
        .post("http://127.0.0.1:8099/v1/chat/completions")
        .json(&body)
        .send()
        .await
        .and_then(|r| r.error_for_status())
        .map_err(|_| "Local router unavailable. Try “show my sessions”.")?;
    let mut bytes = Vec::new();
    while let Some(chunk) = response
        .chunk()
        .await
        .map_err(|_| "Local routing interrupted.")?
    {
        if bytes.len() + chunk.len() > 32768 {
            return Err("Local routing response too large.".into());
        }
        bytes.extend_from_slice(&chunk);
    }
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|_| "Local router returned an unreadable answer.")?;
    Ok(match value["choices"][0]["message"]["content"]
        .as_str()
        .map(str::trim)
    {
        Some("A") => "attention",
        Some("B") => "sessions",
        _ => "other",
    }
    .into())
}
