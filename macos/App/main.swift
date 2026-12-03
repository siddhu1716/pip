import AppKit

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
let runtime = support.appendingPathComponent("Pip/DesktopRuntime/venv/bin/python3")
let ready = support.appendingPathComponent("Pip/DesktopRuntime/desktop-v1.ready")
let script = Bundle.main.resourceURL!.appendingPathComponent("Desktop/macos/launch.py")
let delegate: NSApplicationDelegate
if FileManager.default.isExecutableFile(atPath: runtime.path),
   FileManager.default.fileExists(atPath: ready.path), FileManager.default.fileExists(atPath: script.path) {
    delegate = FullDesktop(runtime: runtime, script: script)
} else {
    delegate = Pet()
}
app.delegate = delegate
app.run()
