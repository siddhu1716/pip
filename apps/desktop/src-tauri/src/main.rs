#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use continuity::{with_library, DeskState};
use pip_core::{Library, Screenshot};
use serde::Serialize;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use tauri::{Manager, State, WebviewWindow};
use uuid::Uuid;

mod assistant_setup;
mod circle;
mod companion;
mod continuity;
mod gmail;
mod learnkit;
mod local_model;
mod phone_link;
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

/// Reads the words in saved screenshots that have none recorded yet. Returns how many it read.
fn read_saved_text(library: &Library, read: impl Fn(&[u8]) -> Result<String, String>) -> usize {
    let Ok(ids) = library.originals_without_text(500) else {
        return 0;
    };
    let mut count = 0;
    for id in ids {
        let Ok(image) = library.original_bytes(&id) else {
            continue;
        };
        match read(&image) {
            Ok(text) => count += usize::from(library.set_text(&id, &text).is_ok()),
            // No reader now, for example without an OCR language. The next save tries again.
            Err(_) => break,
        }
    }
    count
}

/// One reader at a time. A request while it runs makes it check again when it finishes.
fn read_text_in_background(library: Arc<Library>) {
    static RUNNING: AtomicBool = AtomicBool::new(false);
    static AGAIN: AtomicBool = AtomicBool::new(false);
    AGAIN.store(true, Ordering::SeqCst);
    if RUNNING.swap(true, Ordering::SeqCst) {
        return;
    }
    std::thread::spawn(move || loop {
        AGAIN.store(false, Ordering::SeqCst);
        read_saved_text(&library, pip_platform::screenshot_text);
        RUNNING.store(false, Ordering::SeqCst);
        if !AGAIN.load(Ordering::SeqCst) || RUNNING.swap(true, Ordering::SeqCst) {
            break;
        }
    });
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
    let saved = save(&state, &token, &project, &reason).await?;
    read_text_in_background(Arc::clone(&desk(&state)?.library));
    Ok(saved)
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

/// Decodes the header form of a file name. Invalid escapes stay as they are.
fn percent_decoded(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut decoded = Vec::with_capacity(bytes.len());
    let mut at = 0;
    while at < bytes.len() {
        let pair = bytes
            .get(at + 1..at + 3)
            .and_then(|hex| std::str::from_utf8(hex).ok())
            .and_then(|hex| u8::from_str_radix(hex, 16).ok());
        match (bytes[at], pair) {
            (b'%', Some(byte)) => {
                decoded.push(byte);
                at += 3;
            }
            (byte, _) => {
                decoded.push(byte);
                at += 1;
            }
        }
    }
    String::from_utf8_lossy(&decoded).into_owned()
}

/// Saves a picture pasted or dropped into the Desk, in one step.
#[tauri::command(async)]
fn save_image_bytes(
    state: DeskState<'_>,
    request: tauri::ipc::Request<'_>,
) -> Result<Screenshot, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("Paste or drop a PNG or JPEG picture.".into());
    };
    let header = |name: &str| {
        request
            .headers()
            .get(name)
            .and_then(|value| value.to_str().ok())
    };
    let origin = match header("x-pip-origin") {
        Some("drop") => "Dropped file",
        _ => "Pasted image",
    };
    let name = percent_decoded(header("x-pip-filename").unwrap_or_default());
    let library = Arc::clone(&desk(&state)?.library);
    let saved = library
        .save_image(bytes, &name, origin)
        .map_err(|error| error.to_string())?;
    read_text_in_background(library);
    Ok(saved)
}

#[tauri::command]
async fn annotate_screenshot(
    state: DeskState<'_>,
    capture_id: i64,
    project: String,
    reason: String,
) -> Result<Screenshot, String> {
    with_library(&state, move |library| {
        library.annotate(capture_id, &project, &reason)
    })
    .await
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, pressed, event| {
                    use tauri_plugin_global_shortcut::ShortcutState;
                    if *pressed == circle::shortcut() && event.state() == ShortcutState::Pressed {
                        circle::from_shortcut(app);
                    }
                })
                .build(),
        )
        .setup(|app| {
            let profile = app.path().app_data_dir()?;
            let desk = Desk::new(&profile)?;
            let library = Arc::clone(&desk.library);
            read_text_in_background(Arc::clone(&library));
            app.manage(Mutex::new(desk));
            app.manage(learnkit::Memory::open(&profile));
            app.manage(circle::Circle::default());
            // Another app may already own the shortcut. The Desk's buttons still open the circle.
            {
                use tauri_plugin_global_shortcut::GlobalShortcutExt;
                let registered = app.global_shortcut().register(circle::shortcut()).is_ok();
                app.state::<circle::Circle>()
                    .shortcut_registered(registered);
            }
            app.manage(phone_link::PhoneLink::default());
            phone_link::resume(app.handle().clone());
            app.manage(whisper::SpeechWorkers::default());
            app.manage(local_model::LocalModel::default());
            local_model::start_when_installed(app.handle().clone());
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
            local_model::local_model_state,
            local_model::install_local_model,
            local_model::start_local_model,
            continuity::phone_brief,
            gmail::gmail_connected,
            gmail::connect_gmail,
            gmail::forget_gmail,
            gmail::gmail_brief,
            pick_screenshot,
            save_screenshot,
            search_screenshots,
            open_screenshot,
            save_image_bytes,
            annotate_screenshot,
            circle::circle_shortcut,
            circle::start_circle,
            circle::circle_frame,
            circle::reveal_circle,
            circle::close_circle,
            circle::read_circle,
            circle::ask_circle,
            circle::save_circle_window,
            learnkit::memory_plugins,
            learnkit::set_learnkit,
            learnkit::learn_routine,
            learnkit::learned_routines,
            continuity::import_legacy_profile,
            continuity::latest_legacy_import,
            continuity::rollback_legacy_import,
            continuity::search_legacy_items,
            continuity::search_phone_items,
            continuity::open_phone_item,
            phone_link::phone_link_state,
            phone_link::set_phone_link,
            phone_link::pair_phone,
            phone_link::remove_phone,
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
        .build(tauri::generate_context!())
        .expect("open Pip Desk")
        .run(|app, event| {
            // Pip's local model runs only while the Desk is open.
            if let tauri::RunEvent::Exit = event {
                app.state::<local_model::LocalModel>().stop();
            }
        });
}

#[cfg(test)]
mod command_tests;
