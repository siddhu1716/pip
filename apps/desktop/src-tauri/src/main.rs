#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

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

    fn save(&mut self, token: &str, project: &str, reason: &str) -> Result<Screenshot, String> {
        let (_, path) = self
            .pending
            .as_ref()
            .filter(|(selected, _)| selected == token)
            .ok_or("Choose the screenshot again.")?;
        let saved = self
            .library
            .save_screenshot(path, project, reason)
            .map_err(|error| error.to_string())?;
        self.pending = None;
        Ok(saved)
    }

    fn search(&self, query: &str) -> Result<Vec<Screenshot>, String> {
        self.library
            .search(query)
            .map_err(|error| error.to_string())
    }

    fn open(
        &self,
        id: &str,
        viewer: impl FnOnce(&Path) -> Result<(), String>,
    ) -> Result<(), String> {
        let original = self
            .library
            .original(id)
            .map_err(|error| error.to_string())?;
        viewer(&original)
    }
}

fn desk(state: &Mutex<Desk>) -> Result<MutexGuard<'_, Desk>, String> {
    state
        .lock()
        .map_err(|_| "Reopen Pip to use your library.".to_owned())
}

#[tauri::command(async)]
fn pick_screenshot(
    window: WebviewWindow,
    state: State<'_, Mutex<Desk>>,
) -> Result<Option<Selection>, String> {
    let selected = pip_platform::pick_screenshot(&window)?;
    desk(&state)?.picker_result(selected)
}

#[tauri::command(async)]
fn save_screenshot(
    state: State<'_, Mutex<Desk>>,
    token: String,
    project: String,
    reason: String,
) -> Result<Screenshot, String> {
    desk(&state)?.save(&token, &project, &reason)
}

#[tauri::command(async)]
fn search_screenshots(
    state: State<'_, Mutex<Desk>>,
    query: String,
) -> Result<Vec<Screenshot>, String> {
    desk(&state)?.search(&query)
}

#[tauri::command(async)]
fn open_screenshot(state: State<'_, Mutex<Desk>>, id: String) -> Result<(), String> {
    desk(&state)?.open(&id, pip_platform::open_original)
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
