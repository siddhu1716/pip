//! Circle to ask and saving a window.
//! The display copy stays in memory only while the overlay is open. A circled part is read or sent to
//! the local model, then dropped. Only a window the user chooses to save reaches the library.
use crate::continuity::{with_library, DeskState};
use base64::{engine::general_purpose::STANDARD, Engine};
use pip_core::capture::{crop, jpeg, png, Area};
use pip_core::Screenshot;
use pip_platform::capture::{grab_screen, shown_windows, Frame, ScreenRect, ShownWindow};
use serde::{Deserialize, Serialize};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_global_shortcut::{Code, Modifiers, Shortcut};

pub const LABEL: &str = "circle";

/// Windows: Ctrl+Alt+Space. Mac: Shift+Command+Space, since Control+Option+Space switches input sources.
pub fn shortcut() -> Shortcut {
    #[cfg(target_os = "macos")]
    return Shortcut::new(Some(Modifiers::SHIFT | Modifiers::SUPER), Code::Space);
    #[cfg(not(target_os = "macos"))]
    Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::Space)
}

const SHORTCUT_LABEL: &str = if cfg!(target_os = "macos") {
    "Shift Command Space"
} else {
    "Ctrl Alt Space"
};

#[derive(Default)]
pub struct Circle {
    grab: Mutex<Option<Grab>>,
    restore_desk: AtomicBool,
    shortcut: AtomicBool,
}

impl Circle {
    pub fn shortcut_registered(&self, registered: bool) {
        self.shortcut.store(registered, Ordering::SeqCst);
    }

    fn held(&self) -> Result<MutexGuard<'_, Option<Grab>>, String> {
        self.grab
            .lock()
            .map_err(|_| "Close the circle and try again.".to_owned())
    }

    fn with<T>(&self, use_grab: impl FnOnce(&Grab) -> Result<T, String>) -> Result<T, String> {
        let held = self.held()?;
        let grab = held
            .as_ref()
            .ok_or("Circle something again. Pip already let go of that screen.")?;
        use_grab(grab)
    }

    fn keep(&self, grab: Grab) -> Result<(), String> {
        *self.held()? = Some(grab);
        Ok(())
    }

    /// Forgets the display copy. Nothing of it remains in Pip.
    fn release(&self) {
        if let Ok(mut held) = self.grab.lock() {
            *held = None;
        }
    }
}

pub struct Grab {
    frame: Frame,
    windows: Vec<ShownWindow>,
    mode: &'static str,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Overlay {
    image: String,
    width: u32,
    height: u32,
    mode: &'static str,
    shortcut: &'static str,
    windows: Vec<Shown>,
}

/// A window's place as fractions of the display, so the overlay can match any scaling.
#[derive(Serialize)]
pub struct Shown {
    title: String,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
}

/// What the user circled, as fractions of the display.
#[derive(Clone, Copy, Deserialize)]
pub struct Part {
    x: f64,
    y: f64,
    width: f64,
    height: f64,
}

impl Grab {
    pub fn new(frame: Frame, windows: Vec<ShownWindow>, mode: &str) -> Self {
        let mode = if mode == "save" { "save" } else { "ask" };
        Self {
            frame,
            windows,
            mode,
        }
    }

    fn overlay(&self) -> Overlay {
        let (width, height) = (self.frame.width, self.frame.height);
        let image = jpeg(width, height, &self.frame.rgba, width.max(height));
        let share = |value: u32, of: u32| f64::from(value) / f64::from(of);
        Overlay {
            image: format!("data:image/jpeg;base64,{}", STANDARD.encode(image)),
            width,
            height,
            mode: self.mode,
            shortcut: SHORTCUT_LABEL,
            windows: self
                .windows
                .iter()
                .map(|shown| Shown {
                    title: shown.title.clone(),
                    x: share(shown.x, width),
                    y: share(shown.y, height),
                    width: share(shown.width, width),
                    height: share(shown.height, height),
                })
                .collect(),
        }
    }

    /// The circled pixels as width, height and RGBA.
    fn part(&self, part: Part) -> Result<(u32, u32, Vec<u8>), String> {
        let (width, height) = (self.frame.width, self.frame.height);
        let area = Area::from_fractions(width, height, part.x, part.y, part.width, part.height)
            .ok_or("Circle a larger area.")?;
        Ok((
            area.width,
            area.height,
            crop(width, height, &self.frame.rgba, area),
        ))
    }

    /// The whole chosen window, or the whole display, as a PNG and its title.
    fn window(&self, index: Option<usize>) -> Result<(Vec<u8>, String), String> {
        let (width, height) = (self.frame.width, self.frame.height);
        let (area, title) = match index {
            Some(index) => {
                let shown = self
                    .windows
                    .get(index)
                    .ok_or("Pip can't find that window. Try again.")?;
                let area = Area {
                    x: shown.x,
                    y: shown.y,
                    width: shown.width,
                    height: shown.height,
                };
                (area, shown.title.clone())
            }
            None => (
                Area {
                    x: 0,
                    y: 0,
                    width,
                    height,
                },
                "Screen".to_owned(),
            ),
        };
        let pixels = crop(width, height, &self.frame.rgba, area);
        let encoded = png(area.width, area.height, &pixels);
        if pixels.is_empty() || encoded.is_empty() {
            return Err("Pip couldn't copy that window.".into());
        }
        Ok((encoded, title))
    }
}

fn overlay_window(app: &AppHandle) -> Result<(tauri::WebviewWindow, bool), String> {
    if let Some(window) = app.get_webview_window(LABEL) {
        return Ok((window, false));
    }
    WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("index.html".into()))
        .title("Circle to ask")
        .decorations(false)
        .resizable(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .shadow(false)
        .visible(false)
        .disable_drag_drop_handler()
        .build()
        .map(|window| (window, true))
        .map_err(|_| "Pip couldn't open the circle.".to_owned())
}

fn screen_under_cursor(app: &AppHandle) -> Result<(ScreenRect, f64), String> {
    let monitor = app
        .cursor_position()
        .ok()
        .and_then(|at| app.monitor_from_point(at.x, at.y).ok().flatten())
        .or_else(|| app.primary_monitor().ok().flatten())
        .ok_or("Pip can't find your display.")?;
    let (position, size) = (monitor.position(), monitor.size());
    let screen = ScreenRect {
        x: position.x,
        y: position.y,
        width: size.width,
        height: size.height,
    };
    Ok((screen, monitor.scale_factor()))
}

/// Copies the display under the pointer and opens the overlay on it.
pub async fn open(app: &AppHandle, mode: &str) -> Result<(), String> {
    let circle = app.state::<Circle>();
    let desk = app.get_webview_window("main");
    // Pip steps out of the way when it is in front, so the copy shows what's behind it.
    if let Some(desk) = desk
        .as_ref()
        .filter(|desk| desk.is_focused().unwrap_or(false) && desk.is_visible().unwrap_or(false))
    {
        desk.hide().map_err(|_| "Pip couldn't step aside.")?;
        circle.restore_desk.store(true, Ordering::SeqCst);
        tauri::async_runtime::spawn_blocking(|| {
            std::thread::sleep(std::time::Duration::from_millis(220))
        })
        .await
        .ok();
    }
    let copied = async {
        let (screen, scale) = screen_under_cursor(app)?;
        let (frame, windows) = tauri::async_runtime::spawn_blocking(move || {
            grab_screen(screen, scale).map(|frame| (frame, shown_windows(screen)))
        })
        .await
        .map_err(|_| "Pip couldn't copy the screen.")??;
        circle.keep(Grab::new(frame, windows, mode))?;
        let (window, created) = overlay_window(app)?;
        window
            .set_position(PhysicalPosition::new(screen.x, screen.y))
            .and_then(|_| window.set_size(PhysicalSize::new(screen.width, screen.height)))
            .map_err(|_| "Pip couldn't place the circle.")?;
        // A new overlay loads its frame on start. A reused one is told to load the new frame.
        if !created {
            let _ = window.eval("window.dispatchEvent(new Event('pip-circle'))");
        }
        Ok::<(), String>(())
    };
    let result = copied.await;
    if result.is_err() {
        circle.release();
        restore_desk(app);
    }
    result
}

fn restore_desk(app: &AppHandle) {
    if app
        .state::<Circle>()
        .restore_desk
        .swap(false, Ordering::SeqCst)
    {
        if let Some(desk) = app.get_webview_window("main") {
            let _ = desk.show();
            let _ = desk.set_focus();
        }
    }
}

/// Opens the overlay from the shortcut. A failure is shown in the Desk, since nothing else is open.
pub fn from_shortcut(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if let Err(message) = open(&app, "ask").await {
            if let Some(desk) = app.get_webview_window("main") {
                let _ = desk.show();
                let _ = desk.set_focus();
                let detail = serde_json::to_string(&message).unwrap_or_default();
                let _ = desk.eval(format!(
                    "window.dispatchEvent(new CustomEvent('pip-circle-error', {{ detail: {detail} }}))"
                ));
            }
        }
    });
}

#[derive(Serialize)]
pub struct ShortcutState {
    label: &'static str,
    registered: bool,
}

#[tauri::command]
pub fn circle_shortcut(circle: tauri::State<'_, Circle>) -> ShortcutState {
    ShortcutState {
        label: SHORTCUT_LABEL,
        registered: circle.shortcut.load(Ordering::SeqCst),
    }
}

#[tauri::command]
pub async fn start_circle(app: AppHandle, mode: String) -> Result<(), String> {
    open(&app, &mode).await
}

#[tauri::command]
pub fn circle_frame(circle: tauri::State<'_, Circle>) -> Result<Overlay, String> {
    circle.with(|grab| Ok(grab.overlay()))
}

#[tauri::command]
pub fn reveal_circle(app: AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window(LABEL)
        .ok_or("Pip couldn't show the circle.")?;
    window
        .show()
        .and_then(|_| window.set_focus())
        .map_err(|_| "Pip couldn't show the circle.".into())
}

#[tauri::command]
pub fn close_circle(app: AppHandle) -> Result<(), String> {
    app.state::<Circle>().release();
    if let Some(window) = app.get_webview_window(LABEL) {
        let _ = window.hide();
    }
    restore_desk(&app);
    Ok(())
}

/// The words in the circled part, read on this computer. Empty where no reader is available.
#[tauri::command]
pub async fn read_circle(app: AppHandle, part: Part) -> Result<String, String> {
    let (width, height, pixels) = app.state::<Circle>().with(|grab| grab.part(part))?;
    tauri::async_runtime::spawn_blocking(move || {
        pip_platform::screenshot_text(&png(width, height, &pixels)).unwrap_or_default()
    })
    .await
    .map_err(|_| "Pip couldn't read that part.".to_owned())
}

#[tauri::command]
pub async fn ask_circle(
    app: AppHandle,
    webview: tauri::Webview,
    part: Part,
    question: String,
    seen: String,
    on_delta: Option<tauri::ipc::JavaScriptChannelId>,
) -> Result<String, String> {
    if question.chars().count() > 1000 || seen.chars().count() > 4000 {
        return Err("Ask a shorter question.".into());
    }
    let (width, height, pixels) = app.state::<Circle>().with(|grab| grab.part(part))?;
    let picture = tauri::async_runtime::spawn_blocking(move || jpeg(width, height, &pixels, 640))
        .await
        .map_err(|_| "Pip couldn't prepare that part.")?;
    let question = match question.trim() {
        "" => "What is this? Explain it briefly.",
        asked => asked,
    };
    let seen: String = seen.trim().chars().take(1200).collect();
    let prompt = if seen.is_empty() {
        format!("Question: {question}")
    } else {
        format!("Question: {question}\n\nText Pip read in the circled part:\n{seen}")
    };
    let on_delta = on_delta.map(|id| id.channel_on(webview));
    crate::companion::local_answer(
        serde_json::json!({
            "model": "pip-local",
            "stream": on_delta.is_some(),
            "max_tokens": 320,
            "temperature": 0.2,
            "chat_template_kwargs": {"enable_thinking": false},
            "messages": [
                {"role": "system", "content": "You are Pip, a local desktop companion. The user circled part of their screen. Answer their question about it briefly and concretely in plain text. Say so if the picture is unclear."},
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": format!("data:image/jpeg;base64,{}", STANDARD.encode(picture))}}
                ]}
            ]
        }),
        on_delta,
    )
    .await
}

/// Saves the whole chosen window, or the whole display, never the circled part alone.
#[tauri::command]
pub async fn save_circle_window(
    app: AppHandle,
    state: DeskState<'_>,
    window: Option<usize>,
) -> Result<Screenshot, String> {
    let (image, title) = app.state::<Circle>().with(|grab| grab.window(window))?;
    let saved = with_library(&state, move |library| library.save_window(&image, &title)).await?;
    let library = Arc::clone(&crate::desk(&state)?.library);
    crate::read_text_in_background(library);
    Ok(saved)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn grab() -> Grab {
        let (width, height) = (100u32, 50u32);
        let rgba = (0..width * height)
            .flat_map(|i| [(i % width) as u8, (i / width) as u8, 9, 255])
            .collect();
        let windows = vec![ShownWindow {
            title: "Notes — Draft".into(),
            x: 50,
            y: 10,
            width: 40,
            height: 30,
        }];
        Grab::new(
            Frame {
                width,
                height,
                rgba,
            },
            windows,
            "ask",
        )
    }

    #[test]
    fn the_overlay_gets_the_display_and_window_places_as_fractions() {
        let overlay = grab().overlay();
        assert!(overlay.image.starts_with("data:image/jpeg;base64,"));
        assert_eq!(
            (overlay.width, overlay.height, overlay.mode),
            (100, 50, "ask")
        );
        let shown = &overlay.windows[0];
        assert_eq!(
            (shown.x, shown.y, shown.width, shown.height),
            (0.5, 0.2, 0.4, 0.6)
        );
        assert_eq!(
            Grab::new(
                Frame {
                    width: 1,
                    height: 1,
                    rgba: vec![0; 4]
                },
                vec![],
                "save"
            )
            .mode,
            "save"
        );
    }

    fn size(png: &[u8]) -> (u32, u32) {
        let number = |at: usize| u32::from_be_bytes(png[at..at + 4].try_into().unwrap());
        (number(16), number(20))
    }

    #[test]
    fn saving_keeps_the_whole_window_not_the_circled_part() {
        let grab = grab();
        let (width, height, part) = grab
            .part(Part {
                x: 0.6,
                y: 0.4,
                width: 0.1,
                height: 0.2,
            })
            .unwrap();
        assert_eq!((width, height, part.len()), (10, 10, 400));
        let (saved, title) = grab.window(Some(0)).unwrap();
        assert_eq!((size(&saved), title.as_str()), ((40, 30), "Notes — Draft"));
        let (screen, title) = grab.window(None).unwrap();
        assert_eq!((size(&screen), title.as_str()), ((100, 50), "Screen"));
        assert!(grab.window(Some(1)).is_err());
        assert!(grab
            .part(Part {
                x: 0.1,
                y: 0.1,
                width: 0.01,
                height: 0.01
            })
            .is_err());
    }

    #[test]
    fn closing_lets_go_of_the_display_copy() {
        let circle = Circle::default();
        circle.keep(grab()).unwrap();
        assert!(circle.with(|grab| Ok(grab.overlay())).is_ok());
        circle.release();
        assert!(circle.with(|grab| Ok(grab.overlay())).is_err());
    }
}
