//! Copies one display's pixels into memory and lists the windows shown on it.
use crate::capture::{Frame, ScreenRect, ShownWindow};
use std::ffi::c_void;
use windows::core::BOOL;
use windows::Win32::Foundation::{HWND, LPARAM, RECT};
use windows::Win32::Graphics::Dwm::{
    DwmGetWindowAttribute, DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS,
};
use windows::Win32::Graphics::Gdi::{
    BitBlt, CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC,
    SelectObject, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, CAPTUREBLT, DIB_RGB_COLORS, HBITMAP, HDC,
    ROP_CODE, SRCCOPY,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, GetClassNameW, GetWindowLongPtrW, GetWindowTextW, GetWindowThreadProcessId,
    IsIconic, IsWindowVisible, GWL_EXSTYLE, WS_EX_TOOLWINDOW,
};

struct ScreenDc(HDC);
impl Drop for ScreenDc {
    fn drop(&mut self) {
        unsafe { ReleaseDC(None, self.0) };
    }
}
struct MemoryDc(HDC);
impl Drop for MemoryDc {
    fn drop(&mut self) {
        let _ = unsafe { DeleteDC(self.0) };
    }
}
struct Bitmap(HBITMAP);
impl Drop for Bitmap {
    fn drop(&mut self) {
        let _ = unsafe { DeleteObject(self.0.into()) };
    }
}

pub fn grab(screen: ScreenRect) -> Result<Frame, String> {
    let failed = || "Windows couldn't copy the screen.".to_owned();
    let (width, height) = (screen.width as i32, screen.height as i32);
    let info = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: width,
            // A negative height gives rows from the top, as the frame stores them.
            biHeight: -height,
            biPlanes: 1,
            biBitCount: 32,
            biCompression: BI_RGB.0,
            ..Default::default()
        },
        ..Default::default()
    };
    unsafe {
        let screen_dc = ScreenDc(GetDC(None));
        if screen_dc.0.is_invalid() {
            return Err(failed());
        }
        let memory = MemoryDc(CreateCompatibleDC(Some(screen_dc.0)));
        if memory.0.is_invalid() {
            return Err(failed());
        }
        let mut bits: *mut c_void = std::ptr::null_mut();
        let bitmap = Bitmap(
            CreateDIBSection(Some(screen_dc.0), &info, DIB_RGB_COLORS, &mut bits, None, 0)
                .map_err(|_| failed())?,
        );
        if bits.is_null() {
            return Err(failed());
        }
        let previous = SelectObject(memory.0, bitmap.0.into());
        // CAPTUREBLT includes layered windows such as menus and tooltips.
        let copied = BitBlt(
            memory.0,
            0,
            0,
            width,
            height,
            Some(screen_dc.0),
            screen.x,
            screen.y,
            ROP_CODE(SRCCOPY.0 | CAPTUREBLT.0),
        );
        SelectObject(memory.0, previous);
        copied.map_err(|_| failed())?;
        let length = screen.width as usize * screen.height as usize * 4;
        let mut rgba = std::slice::from_raw_parts(bits.cast::<u8>(), length).to_vec();
        for pixel in rgba.chunks_exact_mut(4) {
            pixel.swap(0, 2);
            pixel[3] = 255;
        }
        Ok(Frame {
            width: screen.width,
            height: screen.height,
            rgba,
        })
    }
}

fn text(read: impl FnOnce(&mut [u16]) -> i32) -> String {
    let mut buffer = [0u16; 512];
    let length = read(&mut buffer).clamp(0, buffer.len() as i32) as usize;
    String::from_utf16_lossy(&buffer[..length])
}

unsafe extern "system" fn collect(window: HWND, list: LPARAM) -> BOOL {
    let list = &mut *(list.0 as *mut Vec<HWND>);
    list.push(window);
    BOOL(1)
}

/// Visible, uncloaked application windows from other processes, top-most first.
pub fn shown(screen: ScreenRect) -> Vec<ShownWindow> {
    let mut handles: Vec<HWND> = Vec::new();
    if unsafe { EnumWindows(Some(collect), LPARAM(&mut handles as *mut _ as isize)) }.is_err() {
        return Vec::new();
    }
    let own = std::process::id();
    handles
        .into_iter()
        .filter_map(|window| unsafe {
            if !IsWindowVisible(window).as_bool() || IsIconic(window).as_bool() {
                return None;
            }
            let mut process = 0;
            GetWindowThreadProcessId(window, Some(&mut process));
            if process == own
                || GetWindowLongPtrW(window, GWL_EXSTYLE) as u32 & WS_EX_TOOLWINDOW.0 != 0
            {
                return None;
            }
            let mut cloaked = 0u32;
            let _ = DwmGetWindowAttribute(
                window,
                DWMWA_CLOAKED,
                (&mut cloaked as *mut u32).cast(),
                size_of::<u32>() as u32,
            );
            let class = text(|buffer| GetClassNameW(window, buffer));
            if cloaked != 0
                || matches!(
                    class.as_str(),
                    "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd"
                )
            {
                return None;
            }
            // Untitled visible windows are mostly transparent helpers and overlays.
            let title = text(|buffer| GetWindowTextW(window, buffer));
            if title.trim().is_empty() {
                return None;
            }
            let mut bounds = RECT::default();
            DwmGetWindowAttribute(
                window,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                (&mut bounds as *mut RECT).cast(),
                size_of::<RECT>() as u32,
            )
            .ok()?;
            crate::capture::clip(
                screen,
                title,
                bounds.left,
                bounds.top,
                bounds.right,
                bounds.bottom,
            )
        })
        .collect()
}
