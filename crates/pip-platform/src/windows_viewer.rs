//! Some packaged image associations dispatch through the user's shell desktop.
//! For an isolated input desktop, a classic viewer can receive the file directly.
use std::{
    ffi::c_void,
    os::windows::ffi::OsStrExt,
    path::{Path, PathBuf},
    process::Command,
};

#[link(name = "user32")]
extern "system" {
    fn GetThreadDesktop(id: u32) -> *mut c_void;
    fn GetUserObjectInformationW(
        handle: *mut c_void,
        index: i32,
        buffer: *mut c_void,
        length: u32,
        needed: *mut u32,
    ) -> i32;
}
#[link(name = "kernel32")]
extern "system" {
    fn GetCurrentThreadId() -> u32;
}
#[link(name = "shlwapi")]
extern "system" {
    fn AssocQueryStringW(
        flags: u32,
        field: u32,
        association: *const u16,
        extra: *const u16,
        out: *mut u16,
        size: *mut u32,
    ) -> i32;
}

fn separate_desktop() -> bool {
    let mut buffer = [0u16; 256];
    let mut needed = 0;
    // UOI_NAME reads the name into our fixed buffer. The thread owns its desktop handle.
    let ok = unsafe {
        GetUserObjectInformationW(
            GetThreadDesktop(GetCurrentThreadId()),
            2,
            buffer.as_mut_ptr().cast(),
            (buffer.len() * 2) as u32,
            &mut needed,
        )
    };
    ok != 0
        && !String::from_utf16_lossy(
            &buffer[..buffer.iter().position(|v| *v == 0).unwrap_or(buffer.len())],
        )
        .eq_ignore_ascii_case("default")
}
fn has_associated_executable(path: &Path) -> bool {
    let Some(ext) = path.extension() else {
        return false;
    };
    let mut assoc = vec![b'.' as u16];
    assoc.extend(ext.encode_wide());
    assoc.push(0);
    let mut out = [0u16; 1024];
    let mut len = out.len() as u32;
    // ASSOCSTR_EXECUTABLE distinguishes a direct executable from a shell broker.
    unsafe {
        AssocQueryStringW(
            0,
            2,
            assoc.as_ptr(),
            std::ptr::null(),
            out.as_mut_ptr(),
            &mut len,
        ) == 0
    }
}
fn classic_viewer(path: &Path) -> Result<(), String> {
    for variable in ["ProgramFiles(x86)", "ProgramFiles"] {
        if let Some(base) = std::env::var_os(variable) {
            let edge = PathBuf::from(base).join("Microsoft/Edge/Application/msedge.exe");
            if edge.is_file()
                && Command::new(edge)
                    .args(["--inprivate", "--new-window"])
                    .arg(path)
                    .spawn()
                    .is_ok()
            {
                return Ok(());
            }
        }
    }
    Err("Windows could not find a local image viewer. Choose a default app for this file type in Settings.".into())
}
pub fn open(path: &Path) -> Result<(), String> {
    if separate_desktop() && !has_associated_executable(path) && classic_viewer(path).is_ok() {
        return Ok(());
    }
    tauri_plugin_opener::open_path(path, None::<&str>).or_else(|_| classic_viewer(path))
}
