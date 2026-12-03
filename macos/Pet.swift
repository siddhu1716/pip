import AppKit

final class SproutButton: NSButton {
    override func mouseDown(with event: NSEvent) {
        let origin = NSEvent.mouseLocation
        while let next = window?.nextEvent(matching: [.leftMouseDragged, .leftMouseUp]) {
            if next.type == .leftMouseUp {
                _ = sendAction(action, to: target)
                return
            }
            let position = NSEvent.mouseLocation
            if hypot(position.x - origin.x, position.y - origin.y) > 4 {
                window?.performDrag(with: event)
                return
            }
        }
    }
}

final class Pet: NSObject, NSApplicationDelegate {
    private let directory: URL?
    private var panel: NSPanel?
    private var status: NSStatusItem?
    private let popover = NSPopover()
    private let button = SproutButton(frame: NSRect(x: 0, y: 0, width: 86, height: 86))
    private(set) var companion: Companion?
    var isOpen: Bool { popover.isShown }

    init(directory: URL? = nil) { self.directory = directory }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            let library = try Library(directory: directory ?? Library.defaultDirectory())
            let controller = Companion(library: library)
            companion = controller
            popover.contentViewController = controller
            popover.contentSize = NSSize(width: 355, height: 570)
            popover.behavior = .transient
            setupMenus()
            controller.focusTitleChanged = { [weak self] title in self?.status?.button?.title = title }
            controller.refreshFocus()
            NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(didWake),
                                                              name: NSWorkspace.didWakeNotification, object: nil)
            let frame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1024, height: 768)
            let panel = NSPanel(contentRect: NSRect(x: frame.maxX - 115, y: frame.minY + 30, width: 86, height: 86),
                                styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
            panel.backgroundColor = .clear
            panel.isOpaque = false
            panel.hasShadow = false
            panel.hidesOnDeactivate = false
            panel.level = .floating
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            button.isBordered = false
            button.title = ""
            button.imageScaling = .scaleProportionallyUpOrDown
            button.image = Bundle.main.url(forResource: "Sprout", withExtension: "png").flatMap { NSImage(contentsOf: $0) }
                ?? NSImage(systemSymbolName: "leaf.fill", accessibilityDescription: "Sprout")
            button.setAccessibilityLabel("Open Pip")
            button.toolTip = "Click to open Pip. Drag to move Sprout."
            button.target = self
            button.action = #selector(toggle)
            panel.contentView = button
            self.panel = panel
            panel.orderFrontRegardless()
            if directory == nil, !UserDefaults.standard.bool(forKey: "PipDidIntroducePreview") {
                UserDefaults.standard.set(true, forKey: "PipDidIntroducePreview")
                show()
            }
        } catch {
            let alert = NSAlert(error: error)
            alert.runModal()
            NSApp.terminate(nil)
        }
    }

    private func setupMenus() {
        let status = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        status.button?.title = "Pip"
        let menu = NSMenu()
        let open = menu.addItem(withTitle: "Open Pip", action: #selector(show), keyEquivalent: "")
        open.target = self
        if let setup = Bundle.main.resourceURL?.appendingPathComponent("Desktop/macos/setup_desktop.command"), FileManager.default.isExecutableFile(atPath: setup.path) {
            menu.addItem(withTitle: "Set up full desktop…", action: #selector(installDesktop), keyEquivalent: "").target = self
        }
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit Pip", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        status.menu = menu
        self.status = status

        let main = NSMenu()
        let appItem = NSMenuItem()
        main.addItem(appItem)
        let appMenu = NSMenu(title: "Pip")
        appMenu.addItem(withTitle: "Quit Pip", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem()
        main.addItem(editItem)
        let edit = NSMenu(title: "Edit")
        for (title, action, key) in [("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                                     ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")] {
            edit.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        editItem.submenu = edit
        NSApp.mainMenu = main
    }

    @objc private func installDesktop() {
        if let script = Bundle.main.resourceURL?.appendingPathComponent("Desktop/macos/setup_desktop.command") {
            NSWorkspace.shared.open(script)
        }
    }

    @objc func toggle() { if popover.isShown { popover.performClose(nil) } else { show() } }

    @objc private func didWake(_ note: Notification) { companion?.refreshFocus() }

    @objc func show() {
        guard let panel = panel else { return }
        companion?.refreshFocus()
        panel.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps: true)
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minX)
    }
}
