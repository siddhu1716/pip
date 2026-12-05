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
    let mut messages = vec![json!({"role":"system","content":
        "Classify requests in a coding workspace. waiting means identify agents blocked on the user. list means view the user's coding chats, projects or runs. other means any new action or other question."})];
    for (prompt, label) in [
        ("Any threads on hold until I get back to them?", "waiting"),
        ("Show activity from all my coding assistants", "list"),
        ("How can I configure a shell?", "other"),
        ("Start a new Codex chat", "other"),
        ("Who asked me to authorize a tool?", "waiting"),
        ("What are my recent coding conversations?", "list"),
    ] {
        messages.push(json!({"role":"user","content":prompt}));
        messages.push(json!({"role":"assistant","content":label}));
    }
    messages.push(json!({"role":"user","content":question}));
    let body = json!({
        "model":"pip-router", "temperature":0, "max_tokens":6, "cache_prompt":true,
        "grammar":"root ::= \"waiting\" | \"list\" | \"other\"",
        "chat_template_kwargs":{"enable_thinking":false}, "messages":messages
    });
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
        Some("waiting") => "attention",
        Some("list") => "sessions",
        _ => "other",
    }
    .into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Instant;

    #[test]
    #[ignore = "requires the optional local model on port 8099"]
    fn measure_session_router() {
        let cases = include_str!("../../../../docs/validation/session-router.tsv");
        let mut elapsed = Vec::new();
        let mut correct = 0;
        let mut unrelated_misroutes = 0;
        for case in cases.lines() {
            let (expected, question) = case.split_once('\t').unwrap();
            let start = Instant::now();
            let actual = tauri::async_runtime::block_on(classify_session_question(question.into()))
                .expect("loopback router");
            elapsed.push(start.elapsed().as_millis());
            if actual == expected {
                correct += 1;
            } else {
                unrelated_misroutes += usize::from(expected == "other");
                println!("{question:?}: expected {expected}, received {actual}");
            }
        }
        elapsed.sort_unstable();
        let n = elapsed.len();
        println!(
            "Session router: {correct}/{n}, median {} ms, p95 {} ms",
            elapsed[n / 2],
            elapsed[(n * 95).div_ceil(100) - 1]
        );
        assert_eq!(
            unrelated_misroutes, 0,
            "unrelated requests opened a session view"
        );
        assert!(correct * 100 >= 80 * n, "session intent accuracy regressed");
    }
}
