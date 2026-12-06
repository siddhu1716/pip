//! Copies a display for circle-to-ask and for saving a window. A frame lives only in memory.
//! The Mac adapter's private temporary file is removed before it returns.

/// A display's bounds in physical screen pixels.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ScreenRect {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

/// One display's pixels: RGBA with 8 bits per channel, rows from the top.
pub struct Frame {
    pub width: u32,
    pub height: u32,
    pub rgba: Vec<u8>,
}

/// A window shown on the display when it was copied, in the frame's pixels.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ShownWindow {
    pub title: String,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

const MAX_SIDE: u32 = 16384;

/// Copies the display. `scale` converts its physical pixels to the points macOS uses.
pub fn grab_screen(screen: ScreenRect, scale: f64) -> Result<Frame, String> {
    if screen.width == 0
        || screen.height == 0
        || screen.width > MAX_SIDE
        || screen.height > MAX_SIDE
    {
        return Err("Pip can't copy a display of this size.".into());
    }
    #[cfg(windows)]
    {
        let _ = scale;
        crate::windows_capture::grab(screen)
    }
    #[cfg(target_os = "macos")]
    {
        mac::grab(screen, scale)
    }
    #[cfg(not(any(windows, target_os = "macos")))]
    {
        let _ = scale;
        Err("Copying the screen isn't available on this system.".into())
    }
}

/// Windows shown on the display, top-most first. Empty where Pip can't list them yet, as on the Mac.
pub fn shown_windows(screen: ScreenRect) -> Vec<ShownWindow> {
    #[cfg(windows)]
    {
        crate::windows_capture::shown(screen)
    }
    #[cfg(not(windows))]
    {
        let _ = screen;
        Vec::new()
    }
}

/// The part of a window's bounds on the display, relative to the display. Slivers are dropped.
#[cfg_attr(not(windows), allow(dead_code))]
pub(crate) fn clip(
    screen: ScreenRect,
    title: String,
    left: i32,
    top: i32,
    right: i32,
    bottom: i32,
) -> Option<ShownWindow> {
    let (x, y) = (i64::from(screen.x), i64::from(screen.y));
    let left = i64::from(left).max(x);
    let top = i64::from(top).max(y);
    let right = i64::from(right).min(x + i64::from(screen.width));
    let bottom = i64::from(bottom).min(y + i64::from(screen.height));
    if right - left < 32 || bottom - top < 32 {
        return None;
    }
    Some(ShownWindow {
        title,
        x: (left - x) as u32,
        y: (top - y) as u32,
        width: (right - left) as u32,
        height: (bottom - top) as u32,
    })
}

#[cfg(target_os = "macos")]
mod mac {
    use super::{Frame, ScreenRect};
    use std::os::unix::fs::DirBuilderExt;
    use std::process::Command;

    pub fn grab(screen: ScreenRect, scale: f64) -> Result<Frame, String> {
        let points = |value: i64| (value as f64 / scale.max(1.0)).round() as i64;
        let region = format!(
            "{},{},{},{}",
            points(i64::from(screen.x)),
            points(i64::from(screen.y)),
            points(i64::from(screen.width)),
            points(i64::from(screen.height))
        );
        let unique = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|time| time.as_nanos())
            .unwrap_or_default();
        let folder =
            std::env::temp_dir().join(format!("pip-frame-{}-{unique}", std::process::id()));
        std::fs::DirBuilder::new()
            .mode(0o700)
            .create(&folder)
            .map_err(|_| "Pip couldn't prepare the screen copy.".to_owned())?;
        let file = folder.join("frame.png");
        let copied = Command::new("/usr/sbin/screencapture")
            .args(["-x", "-t", "png", "-R"])
            .arg(&region)
            .arg(&file)
            .status();
        let bytes = std::fs::read(&file);
        let _ = std::fs::remove_dir_all(&folder);
        let denied = || {
            "Allow Pip Desk under Privacy & Security, Screen Recording, then try again.".to_owned()
        };
        if !copied.is_ok_and(|status| status.success()) {
            return Err(denied());
        }
        let image = image::load_from_memory_with_format(
            &bytes.map_err(|_| denied())?,
            image::ImageFormat::Png,
        )
        .map_err(|_| denied())?
        .into_rgba8();
        Ok(Frame {
            width: image.width(),
            height: image.height(),
            rgba: image.into_raw(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: ScreenRect = ScreenRect {
        x: -1920,
        y: 0,
        width: 1920,
        height: 1080,
    };

    #[test]
    fn a_window_is_clipped_to_its_display_and_slivers_are_ignored() {
        let shown = clip(SCREEN, "Editor".into(), -2000, -10, -900, 500).unwrap();
        assert_eq!(
            (shown.x, shown.y, shown.width, shown.height),
            (0, 0, 1020, 500)
        );
        assert!(clip(SCREEN, "Edge".into(), -10, 0, 400, 400).is_none());
        assert!(clip(SCREEN, "Other display".into(), 0, 0, 800, 600).is_none());
    }

    #[test]
    fn an_empty_or_huge_display_is_refused_before_copying() {
        for (width, height) in [(0, 10), (10, 0), (16385, 10)] {
            let screen = ScreenRect {
                x: 0,
                y: 0,
                width,
                height,
            };
            assert!(grab_screen(screen, 1.0).is_err());
        }
    }

    #[cfg(windows)]
    #[test]
    fn windows_copies_a_corner_of_the_desktop_into_memory() {
        let screen = ScreenRect {
            x: 0,
            y: 0,
            width: 64,
            height: 48,
        };
        let frame = grab_screen(screen, 1.0).unwrap();
        assert_eq!(
            (frame.width, frame.height, frame.rgba.len()),
            (64, 48, 64 * 48 * 4)
        );
        assert!(frame.rgba.chunks_exact(4).all(|pixel| pixel[3] == 255));
    }
}
