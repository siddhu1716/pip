import AppKit

/// Launch Services owns this menu-bar app. The shared desktop handles user data and confirmation on quit.
final class FullDesktop: NSObject, NSApplicationDelegate {
    let runtime: URL
    let script: URL
    private let worker = Process()
    private var status: NSStatusItem?
    private let channel = UUID().uuidString
    private var ready = false

    init(runtime: URL, script: URL) {
        self.runtime = runtime
        self.script = script
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "Pip"
        let menu = NSMenu()
        for (title, selector) in [("Show Sprout", #selector(showPet)), ("Open desk", #selector(showDesk)),
                                  ("Set up full desktop…", #selector(setUp)), ("Quit Pip", #selector(quit))] {
            menu.addItem(withTitle: title, action: selector, keyEquivalent: "").target = self
        }
        item.menu = menu
        status = item
        worker.executableURL = runtime
        worker.arguments = [script.path]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PATH"] = [env["PATH"] ?? "/usr/bin:/bin", "/opt/homebrew/bin", "/usr/local/bin",
                       NSHomeDirectory() + "/.local/bin"].joined(separator: ":")
        env["PIP_STATUS_CHANNEL"] = channel
        DistributedNotificationCenter.default().addObserver(self, selector: #selector(receiveStatus(_:)),
            name: Notification.Name("PipDesktopStatus"), object: channel)
        worker.environment = env
        worker.terminationHandler = { _ in DispatchQueue.main.async { NSApp.terminate(nil) } }
        do {
            try worker.run()
        } catch {
            NSAlert(error: error).runModal()
            NSApp.terminate(nil)
        }
    }

    @objc private func receiveStatus(_ note: Notification) {
        ready = true
        let minutes = note.userInfo?["minutes"] as? Int ?? 0
        status?.button?.title = minutes > 0 ? "Pip · \(minutes)m" : "Pip"
    }

    @objc private func showPet() { if ready && worker.isRunning { kill(worker.processIdentifier, SIGUSR1) } }
    @objc private func showDesk() { if ready && worker.isRunning { kill(worker.processIdentifier, SIGUSR2) } }
    @objc private func setUp() {
        NSWorkspace.shared.open(script.deletingLastPathComponent().appendingPathComponent("setup_desktop.command"))
    }
    @objc private func quit() { NSApp.terminate(nil) }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showPet()
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard worker.isRunning else { return .terminateNow }
        worker.terminate()
        return .terminateCancel
    }
}
