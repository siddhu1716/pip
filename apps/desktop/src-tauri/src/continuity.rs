use super::{desk, Desk};
use pip_core::migration::{ImportSummary, LegacyItem};
use pip_core::work::WorkState;
use pip_core::Library;
use std::fmt::Display;
use std::sync::{Arc, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};
use tauri::{State, WebviewWindow};

pub(crate) type DeskState<'a> = State<'a, Mutex<Desk>>;

// Import may copy an entire library. Snapshot the shared library handle before
// doing disk work so an open picker or backup never holds the UI state lock.
pub(crate) async fn with_library<T, E>(
    state: &DeskState<'_>,
    operation: impl FnOnce(&Library) -> Result<T, E> + Send + 'static,
) -> Result<T, String>
where
    T: Send + 'static,
    E: Display,
{
    let library = Arc::clone(&desk(state)?.library);
    tauri::async_runtime::spawn_blocking(move || operation(&library).map_err(|err| err.to_string()))
        .await
        .map_err(|_| "The operation stopped. Reopen Pip and try again.".to_owned())?
}

fn now() -> Result<i64, String> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .ok()
        .and_then(|time| i64::try_from(time.as_secs()).ok())
        .ok_or_else(|| "Check the computer’s clock and try again.".to_owned())
}

#[tauri::command]
pub async fn import_legacy_profile(
    window: WebviewWindow,
    state: DeskState<'_>,
) -> Result<Option<ImportSummary>, String> {
    let folder =
        tauri::async_runtime::spawn_blocking(move || pip_platform::pick_legacy_profile(&window))
            .await
            .map_err(|_| "Pip couldn't open the folder picker.".to_owned())??;
    match folder {
        Some(folder) => with_library(&state, move |library| {
            library.import_legacy_profile(&folder)
        })
        .await
        .map(Some),
        None => Ok(None),
    }
}

#[tauri::command]
pub async fn latest_legacy_import(state: DeskState<'_>) -> Result<Option<ImportSummary>, String> {
    with_library(&state, Library::latest_legacy_import).await
}

#[tauri::command]
pub async fn rollback_legacy_import(state: DeskState<'_>, id: i64) -> Result<(), String> {
    with_library(&state, move |library| library.rollback_legacy_import(id)).await
}

#[tauri::command]
pub async fn search_legacy_items(
    state: DeskState<'_>,
    query: String,
) -> Result<Vec<LegacyItem>, String> {
    with_library(&state, move |library| library.search_legacy_items(&query)).await
}

#[tauri::command]
pub async fn phone_brief(state: DeskState<'_>, day: String) -> Result<Vec<String>, String> {
    with_library(&state, move |library| library.phone_brief(&day)).await
}

#[tauri::command]
pub async fn search_phone_items(
    state: DeskState<'_>,
    query: String,
) -> Result<Vec<LegacyItem>, String> {
    with_library(&state, move |library| library.search_phone_items(&query)).await
}

#[tauri::command]
pub async fn open_phone_item(state: DeskState<'_>, id: String) -> Result<(), String> {
    use pip_core::migration::phone::PhoneTarget;
    with_library(&state, move |library| {
        match library.phone_target(&id).map_err(|err| err.to_string())? {
            PhoneTarget::Link(url) => pip_platform::open_saved_link(&url),
            PhoneTarget::File(file) => pip_platform::open_original(&file),
        }
    })
    .await
}

#[tauri::command]
pub async fn open_legacy_original(
    state: DeskState<'_>,
    import_id: i64,
    id: String,
) -> Result<(), String> {
    with_library(&state, move |library| {
        let path = library
            .legacy_original(import_id, &id)
            .map_err(|err| err.to_string())?;
        pip_platform::open_original(&path)
    })
    .await
}

#[tauri::command]
pub async fn open_legacy_link(
    state: DeskState<'_>,
    import_id: i64,
    id: String,
) -> Result<(), String> {
    with_library(&state, move |library| {
        let url = library
            .legacy_link(import_id, &id)
            .map_err(|err| err.to_string())?;
        pip_platform::open_saved_link(&url)
    })
    .await
}

#[tauri::command]
pub async fn work_state(state: DeskState<'_>) -> Result<WorkState, String> {
    let stamp = now()?;
    with_library(&state, move |library| library.work_state(stamp)).await
}

#[tauri::command]
pub async fn save_checkpoint(
    state: DeskState<'_>,
    request_id: String,
    project: String,
    next_step: String,
) -> Result<WorkState, String> {
    let stamp = now()?;
    with_library(&state, move |library| {
        library.save_checkpoint(&request_id, &project, &next_step, stamp)
    })
    .await
}

#[tauri::command]
pub async fn resume_checkpoint(state: DeskState<'_>, id: String) -> Result<WorkState, String> {
    let stamp = now()?;
    with_library(&state, move |library| library.resume_checkpoint(&id, stamp)).await
}

#[tauri::command]
pub async fn start_focus(
    state: DeskState<'_>,
    request_id: String,
    checkpoint_id: String,
    minutes: u32,
) -> Result<WorkState, String> {
    let stamp = now()?;
    with_library(&state, move |library| {
        library.start_focus(&request_id, &checkpoint_id, minutes, stamp)
    })
    .await
}

#[tauri::command]
pub async fn finish_focus(state: DeskState<'_>, id: String) -> Result<WorkState, String> {
    let stamp = now()?;
    with_library(&state, move |library| library.finish_focus(&id, stamp)).await
}
