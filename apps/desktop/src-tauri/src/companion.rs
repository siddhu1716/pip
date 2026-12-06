use crate::continuity::{with_library, DeskState};
use pip_core::companion::{DayItem, Folder, FoundFile};
use serde::Serialize;
use std::sync::Mutex;
use tauri::WebviewWindow;

#[tauri::command]
pub fn reminder_attention(window: WebviewWindow) -> Result<(), String> {
    if !window.is_focused().map_err(|e| e.to_string())? {
        window
            .request_user_attention(Some(tauri::UserAttentionType::Informational))
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn day_items(state: DeskState<'_>, day: String) -> Result<Vec<DayItem>, String> {
    with_library(&state, move |lib| lib.day_items(&day)).await
}
#[tauri::command]
pub async fn save_day_item(
    state: DeskState<'_>,
    id: String,
    kind: String,
    title: String,
    due: Option<i64>,
) -> Result<(), String> {
    with_library(&state, move |lib| lib.add_day_item(&id, &kind, &title, due)).await
}
#[tauri::command]
pub async fn check_day_item(
    state: DeskState<'_>,
    id: String,
    day: String,
    done: bool,
) -> Result<(), String> {
    with_library(&state, move |lib| lib.check_day_item(&id, &day, done)).await
}
#[tauri::command]
pub async fn remove_day_item(state: DeskState<'_>, id: String) -> Result<(), String> {
    with_library(&state, move |lib| lib.remove_day_item(&id)).await
}
#[tauri::command]
pub async fn search_folders(state: DeskState<'_>) -> Result<Vec<Folder>, String> {
    with_library(&state, |lib| lib.search_folders()).await
}
static SCAN: Mutex<()> = Mutex::new(());
#[tauri::command]
pub async fn choose_search_folder(
    state: DeskState<'_>,
    window: WebviewWindow,
) -> Result<Option<Folder>, String> {
    let folder =
        tauri::async_runtime::spawn_blocking(move || pip_platform::pick_search_folder(&window))
            .await
            .map_err(|_| "Folder picker unavailable.")??;
    let Some(folder) = folder else {
        return Ok(None);
    };
    with_library(&state, move |lib| {
        let _scan = SCAN.lock().map_err(|_| "Restart Pip to refresh folders.")?;
        lib.add_search_folder(&folder)
            .map(Some)
            .map_err(|e| e.to_string())
    })
    .await
}
#[tauri::command]
pub async fn refresh_search_folder(state: DeskState<'_>, id: i64) -> Result<(), String> {
    with_library(&state, move |lib| {
        let _scan = SCAN.lock().map_err(|_| "Restart Pip to refresh folders.")?;
        lib.refresh_search_folder(id).map_err(|e| e.to_string())
    })
    .await
}
#[tauri::command]
pub async fn forget_search_folder(state: DeskState<'_>, id: i64) -> Result<(), String> {
    with_library(&state, move |lib| lib.forget_search_folder(id)).await
}
#[tauri::command]
pub async fn find_files(
    state: DeskState<'_>,
    query: String,
    photos: bool,
) -> Result<Vec<FoundFile>, String> {
    with_library(&state, move |lib| lib.find_files(&query, photos)).await
}
#[tauri::command]
pub async fn reveal_found_file(state: DeskState<'_>, id: i64) -> Result<(), String> {
    let path = with_library(&state, move |lib| lib.locate_file(id)).await?;
    pip_platform::reveal_file(&path)
}
#[derive(Serialize)]
pub struct PhotoProgress {
    id: i64,
    indexed: bool,
    error: Option<String>,
}
#[tauri::command]
pub async fn describe_next_photo(
    state: DeskState<'_>,
    folder: i64,
    after: i64,
) -> Result<Option<PhotoProgress>, String> {
    let Some(photo) = with_library(&state, move |lib| {
        lib.photos_to_read(folder, after)
            .map(|rows| rows.into_iter().next())
    })
    .await?
    else {
        return Ok(None);
    };
    let id = photo.id;
    let (photo, preview) = tauri::async_runtime::spawn_blocking(move || {
        let result = photo.preview();
        (photo, result)
    })
    .await
    .map_err(|_| "Could not prepare the photo.")?;
    let bytes = match preview {
        Ok(b) => b,
        Err(e) => {
            return Ok(Some(PhotoProgress {
                id,
                indexed: false,
                error: Some(e.to_string()),
            }))
        }
    };
    let body = serde_json::json!({"model":"pip-local","max_tokens":80,"temperature":0,"messages":[{"role":"user","content":[{"type":"text","text":"Describe the visible objects and animals in this photo in one short English sentence for local search."},{"type":"image_url","image_url":{"url":pip_platform::photo_data(&bytes)}}]}]});
    let caption = local_answer(body, None).await?;
    with_library(&state, move |lib| lib.save_caption(&photo, &caption)).await?;
    Ok(Some(PhotoProgress {
        id,
        indexed: true,
        error: None,
    }))
}

pub(crate) async fn local_answer(
    body: serde_json::Value,
    on_delta: Option<tauri::ipc::Channel<String>>,
) -> Result<String, String> {
    static CLIENT: std::sync::OnceLock<reqwest::Client> = std::sync::OnceLock::new();
    let client = if let Some(c) = CLIENT.get() {
        c
    } else {
        let new = reqwest::Client::builder()
            .no_proxy()
            .redirect(reqwest::redirect::Policy::none())
            .connect_timeout(std::time::Duration::from_secs(2))
            .timeout(std::time::Duration::from_secs(60))
            .build()
            .map_err(|_| "Local model unavailable.")?;
        CLIENT.get_or_init(|| new)
    };
    let response = client
        .post("http://127.0.0.1:8097/v1/chat/completions")
        .json(&body)
        .send()
        .await
        .and_then(|r| r.error_for_status())
        .map_err(|_| "Start Pip’s local model to use this feature.")?;
    crate::spoken_answer::read_answer(response, on_delta).await
}
#[tauri::command]
pub async fn answer_locally(
    webview: tauri::Webview,
    question: String,
    language: String,
    history: Vec<(String, String)>,
    on_delta: Option<tauri::ipc::JavaScriptChannelId>,
) -> Result<String, String> {
    if question.trim().is_empty()
        || question.chars().count() > 3000
        || language.len() > 36
        || !language
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'-')
        || history.len() > 3
        || history
            .iter()
            .any(|(q, a)| q.chars().count() > 3000 || a.chars().count() > 4000)
    {
        return Err("Start a shorter conversation.".into());
    }
    // An enabled LearnKit adds a learned routine that fits, if it answers quickly.
    let app = tauri::Manager::app_handle(&webview).clone();
    let asked = question.clone();
    let recalled = tauri::async_runtime::spawn_blocking(move || {
        tauri::Manager::state::<crate::learnkit::Memory>(&app).recall(&asked)
    })
    .await
    .ok()
    .flatten();
    let on_delta = on_delta.map(|id| id.channel_on(webview));
    let mut system = format!("You are Pip, a local desktop companion. Answer briefly in the user's language (selected speech locale: {language}). You can answer questions. Your text cannot perform an action. Never claim to have opened, searched, scheduled or sent anything.");
    if let Some(recalled) = recalled {
        system.push_str("\n\nA routine LearnKit learned on this computer, for reference:\n");
        system.push_str(&recalled);
    }
    let mut messages = vec![serde_json::json!({"role":"system","content":system})];
    for (q, a) in history {
        messages.push(serde_json::json!({"role":"user","content":q}));
        messages.push(serde_json::json!({"role":"assistant","content":a}));
    }
    messages.push(serde_json::json!({"role":"user","content":question}));
    local_answer(serde_json::json!({"model":"pip-local","stream":on_delta.is_some(),"max_tokens":180,"chat_template_kwargs":{"enable_thinking":false},"messages":messages}), on_delta).await
}
#[tauri::command(async)]
pub fn open_whatsapp_chat(number: String, text: String) -> Result<(), String> {
    pip_platform::whatsapp_chat(&number, &text)
}

#[tauri::command(async)]
pub fn open_whatsapp_draft(number: String, text: String) -> Result<(), String> {
    pip_platform::whatsapp_draft(&number, &text)
}

#[tauri::command(async)]
pub fn open_prompt_draft(provider: String, text: String) -> Result<(), String> {
    pip_platform::open_prompt(&provider, &text)
}
