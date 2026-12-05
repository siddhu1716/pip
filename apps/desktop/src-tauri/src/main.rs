#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use continuity::{with_library, DeskState};
use pip_core::{Library, Screenshot};
use serde::Serialize;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};
use tauri::{Manager, State, WebviewWindow};
use uuid::Uuid;

mod assistant_setup;
mod companion;
mod continuity;
mod gmail;
mod provider_watch;
mod router;
mod sessions;
mod spoken_answer;
mod whisper;
mod windows;

#[derive(Serialize)]
struct Selection {
    token: String,
    filename: String,
}

struct Desk {
    library: Arc<Library>,
    pending: Option<(String, PathBuf)>,
}

impl Desk {
    fn new(profile: &Path) -> Result<Self, String> {
        Ok(Self {
            library: Arc::new(Library::open(profile).map_err(|error| error.to_string())?),
            pending: None,
        })
    }

    fn picker_result(&mut self, path: Option<PathBuf>) -> Result<Option<Selection>, String> {
        let Some(path) = path else {
            return Ok(None);
        };
        let filename = path
            .file_name()
            .ok_or("Choose an image file.")?
            .to_string_lossy()
            .into_owned();
        let token = Uuid::new_v4().to_string();
        self.pending = Some((token.clone(), path));
        Ok(Some(Selection { token, filename }))
    }

    fn selection(&self, token: &str) -> Result<PathBuf, String> {
        self.pending
            .as_ref()
            .filter(|(selected, _)| selected == token)
            .map(|(_, path)| path.clone())
            .ok_or_else(|| "Choose the screenshot again.".to_owned())
    }

    fn forget(&mut self, token: &str) {
        if self
            .pending
            .as_ref()
            .is_some_and(|(selected, _)| selected == token)
        {
            self.pending = None;
        }
    }
}

fn desk(state: &Mutex<Desk>) -> Result<MutexGuard<'_, Desk>, String> {
    state
        .lock()
        .map_err(|_| "Reopen Pip to use your library.".to_owned())
}

// Decoding, hashing and starting the viewer run outside the Desk lock, so other commands stay responsive.
async fn save(
    state: &Mutex<Desk>,
    token: &str,
    project: &str,
    reason: &str,
) -> Result<Screenshot, String> {
    let path = desk(state)?.selection(token)?;
    let (project, reason) = (project.to_owned(), reason.to_owned());
    let saved = with_library(state, move |library| {
        library.save_screenshot(&path, &project, &reason)
    })
    .await?;
    desk(state)?.forget(token);
    Ok(saved)
}

async fn open(
    state: &Mutex<Desk>,
    id: &str,
    viewer: impl FnOnce(&Path) -> Result<(), String> + Send + 'static,
) -> Result<(), String> {
    let id = id.to_owned();
    with_library(state, move |library| {
        let original = library.original(&id).map_err(|error| error.to_string())?;
        viewer(&original)
    })
    .await
}

#[tauri::command(async)]
fn pick_screenshot(
    window: WebviewWindow,
    state: State<'_, Mutex<Desk>>,
) -> Result<Option<Selection>, String> {
    let selected = pip_platform::pick_screenshot(&window)?;
    desk(&state)?.picker_result(selected)
}

#[tauri::command]
async fn save_screenshot(
    state: DeskState<'_>,
    token: String,
    project: String,
    reason: String,
) -> Result<Screenshot, String> {
    save(&state, &token, &project, &reason).await
}

#[tauri::command]
async fn search_screenshots(
    state: DeskState<'_>,
    query: String,
) -> Result<Vec<Screenshot>, String> {
    with_library(&state, move |library| library.search(&query)).await
}

#[tauri::command]
async fn open_screenshot(state: DeskState<'_>, id: String) -> Result<(), String> {
    open(&state, &id, pip_platform::open_original).await
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let profile = app.path().app_data_dir()?;
            let desk = Desk::new(&profile)?;
            let library = Arc::clone(&desk.library);
            app.manage(Mutex::new(desk));
            app.manage(whisper::SpeechWorkers::default());
            app.manage(sessions::Sessions::new(
                &profile,
                &app.path().resource_dir()?,
                library,
            )?);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            companion::reminder_attention,
            companion::day_items,
            companion::save_day_item,
            companion::check_day_item,
            companion::remove_day_item,
            companion::search_folders,
            companion::choose_search_folder,
            companion::refresh_search_folder,
            companion::forget_search_folder,
            companion::find_files,
            companion::reveal_found_file,
            companion::describe_next_photo,
            companion::open_whatsapp_chat,
            companion::open_whatsapp_draft,
            companion::open_prompt_draft,
            companion::answer_locally,
            assistant_setup::check_device,
            assistant_setup::cloud_connected,
            assistant_setup::save_cloud_key,
            assistant_setup::forget_cloud_key,
            assistant_setup::answer_cloud_question,
            continuity::phone_brief,
            gmail::gmail_connected,
            gmail::connect_gmail,
            gmail::forget_gmail,
            gmail::gmail_brief,
            pick_screenshot,
            save_screenshot,
            search_screenshots,
            open_screenshot,
            continuity::import_legacy_profile,
            continuity::latest_legacy_import,
            continuity::rollback_legacy_import,
            continuity::search_legacy_items,
            continuity::search_phone_items,
            continuity::open_phone_item,
            continuity::open_legacy_original,
            continuity::open_legacy_link,
            continuity::work_state,
            continuity::save_checkpoint,
            continuity::resume_checkpoint,
            continuity::start_focus,
            continuity::finish_focus,
            sessions::session_state,
            router::classify_session_question,
            sessions::open_session_project,
            sessions::enable_session_source,
            sessions::enable_session_hooks,
            sessions::refresh_sessions,
            sessions::reopen_session,
            windows::launch_app,
            windows::speech_languages,
            windows::transcribe_command,
            windows::prepare_command_speech,
            whisper::install_command_speech,
            windows::synthesize_reply,
        ])
        .run(tauri::generate_context!())
        .expect("open Pip Desk");
}

#[cfg(test)]
mod command_tests;
