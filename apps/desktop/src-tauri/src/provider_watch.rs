//! Check for local provider-store changes before starting discovery processes.
use pip_core::sessions::Source;
use std::{
    collections::HashMap,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

#[derive(Default)]
pub struct Watches(HashMap<&'static str, Watch>);

struct Watch {
    root: PathBuf,
    directory: bool,
    signal: Option<ChangeSignal>,
    reconcile_at: Instant,
}

impl Watches {
    pub fn forget(&mut self, source: Source) {
        self.0.remove(source.name());
    }
    pub fn retry(&mut self, source: Source) {
        if let Some(watch) = self.0.get_mut(source.name()) {
            watch.reconcile_at = Instant::now() + Duration::from_secs(60);
        }
    }

    pub fn due(&mut self, source: Source, force: bool) -> bool {
        let home = |variable: &str| {
            std::env::var_os(variable)
                .filter(|v| !v.is_empty())
                .map(PathBuf::from)
        };
        let root = match source {
            Source::Claude => home("CLAUDE_CONFIG_DIR")
                .or_else(|| home("USERPROFILE").map(|p| p.join(".claude")))
                .map(|p| p.join("projects")),
            Source::Copilot => home("COPILOT_HOME")
                .or_else(|| home("USERPROFILE").map(|p| p.join(".copilot")))
                .map(|p| p.join("session-state")),
            Source::VsCode => home("APPDATA").map(|p| p.join("Code/User")),
            Source::Codex => {
                home("CODEX_HOME").or_else(|| home("USERPROFILE").map(|p| p.join(".codex")))
            }
        };
        let Some(root) = root else {
            return true;
        };
        // A running app-server can change approval state without updating its
        // saved files. Keep polling when the reader can find the Codex binary.
        if source == Source::Codex
            && std::env::var_os("PATH").is_some_and(|paths| {
                std::env::split_paths(&paths)
                    .any(|p| p.is_absolute() && p.join("codex.exe").is_file())
            })
        {
            return true;
        }
        self.check(source.name(), root, force)
    }

    fn check(&mut self, key: &'static str, root: PathBuf, force: bool) -> bool {
        let directory = root.is_dir();
        if let Some(watch) = self.0.get(key) {
            if !force
                && watch.root == root
                && watch.directory == directory
                && Instant::now() < watch.reconcile_at
                && (!directory || watch.signal.as_ref().is_some_and(ChangeSignal::quiet))
            {
                return false;
            }
        }
        // Arm before scanning. A change during the scan remains signalled until
        // the next refresh. Periodic reconciliation also covers missed signals.
        let signal = directory.then(|| ChangeSignal::open(&root)).flatten();
        self.0.insert(
            key,
            Watch {
                root,
                directory,
                signal,
                reconcile_at: Instant::now() + Duration::from_secs(300),
            },
        );
        true
    }
}

#[cfg(windows)]
struct ChangeSignal(isize);
#[cfg(windows)]
#[link(name = "kernel32")]
extern "system" {
    fn FindFirstChangeNotificationW(path: *const u16, subtree: i32, filter: u32) -> isize;
    fn FindCloseChangeNotification(handle: isize) -> i32;
    fn WaitForSingleObject(handle: *mut std::ffi::c_void, milliseconds: u32) -> u32;
}
#[cfg(windows)]
impl ChangeSignal {
    fn open(path: &Path) -> Option<Self> {
        use std::os::windows::ffi::OsStrExt;
        let wide: Vec<_> = path
            .as_os_str()
            .encode_wide()
            .chain(std::iter::once(0))
            .collect();
        // The filter covers file names, directory names, sizes and writes.
        let handle =
            unsafe { FindFirstChangeNotificationW(wide.as_ptr(), 1, 0x1 | 0x2 | 0x8 | 0x10) };
        (handle != -1).then(|| Self(handle))
    }
    fn quiet(&self) -> bool {
        // WAIT_TIMEOUT means there has been no change. Errors trigger a rescan.
        unsafe { WaitForSingleObject(self.0 as *mut std::ffi::c_void, 0) == 258 }
    }
}
#[cfg(windows)]
impl Drop for ChangeSignal {
    fn drop(&mut self) {
        unsafe {
            FindCloseChangeNotification(self.0);
        }
    }
}

#[cfg(not(windows))]
struct ChangeSignal;
#[cfg(not(windows))]
impl ChangeSignal {
    fn open(_: &Path) -> Option<Self> {
        None
    }
    fn quiet(&self) -> bool {
        false
    }
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;
    #[test]
    fn changing_a_store_restarts_discovery_only_when_needed() {
        let temp = tempfile::tempdir().unwrap();
        let store = temp.path().join("sessions");
        let mut watches = Watches::default();
        assert!(watches.check("test", store.clone(), false));
        assert!(!watches.check("test", store.clone(), false));
        std::fs::create_dir(&store).unwrap();
        assert!(watches.check("test", store.clone(), false));
        assert!(!watches.check("test", store.clone(), false));
        std::fs::write(store.join("metadata"), b"changed").unwrap();
        let limit = Instant::now() + Duration::from_secs(2);
        while !watches.check("test", store.clone(), false) {
            assert!(
                Instant::now() < limit,
                "Windows did not signal a store change"
            );
            std::thread::sleep(Duration::from_millis(5));
        }
        assert!(!watches.check("test", store.clone(), false));
        assert!(watches.check("test", store, true));
    }
}
