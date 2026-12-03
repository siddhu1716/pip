import AppKit

final class Companion: NSViewController, NSSearchFieldDelegate, NSTableViewDataSource, NSTableViewDelegate {
    let library: Library
    let input = NSTextField()
    let query = NSSearchField()
    let project = NSTextField()
    let nextStep = NSTextField()
    let results = NSTableView()
    let feedback = NSTextField(wrappingLabelWithString: "")
    let checkpointButton = NSButton(title: "Save checkpoint", target: nil, action: nil)
    let copyCheckpointButton = NSButton(title: "Copy checkpoint", target: nil, action: nil)
    let shortFocus = NSButton(title: "25 min", target: nil, action: nil)
    let longFocus = NSButton(title: "50 min", target: nil, action: nil)
    let finishButton = NSButton(title: "Finish early", target: nil, action: nil)
    let focusLabel = NSTextField(labelWithString: "")
    var focusTitleChanged: ((String) -> Void)?
    private var focusTimer: Timer?
    private var running: ProjectFocus?
    let saveButton = NSButton(title: "Save item", target: nil, action: nil)
    let removeButton = NSButton(title: "Delete selected", target: nil, action: nil)
    let openButton = NSButton(title: "Open link", target: nil, action: nil)
    let copyButton = NSButton(title: "Copy", target: nil, action: nil)
    private(set) var items = [SavedItem]()

    init(library: Library) {
        self.library = library
        super.init(nibName: nil, bundle: nil)
    }
    required init?(coder: NSCoder) { nil }

    @objc private func installDesktop() {
        if let url = Bundle.main.resourceURL?.appendingPathComponent("Desktop/macos/setup_desktop.command") {
            NSWorkspace.shared.open(url)
        }
    }

    override func loadView() {
        let host = NSView(frame: NSRect(x: 0, y: 0, width: 355, height: 535))
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 7
        stack.translatesAutoresizingMaskIntoConstraints = false
        host.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: host.leadingAnchor, constant: 18),
            stack.trailingAnchor.constraint(equalTo: host.trailingAnchor, constant: -18),
            stack.topAnchor.constraint(equalTo: host.topAnchor, constant: 16),
            stack.bottomAnchor.constraint(lessThanOrEqualTo: host.bottomAnchor, constant: -12)
        ])
        func row(_ control: NSView, full: Bool = true) {
            stack.addArrangedSubview(control)
            if full { control.widthAnchor.constraint(equalTo: stack.widthAnchor).isActive = true }
        }
        func heading(_ title: String) -> NSTextField {
            let label = NSTextField(labelWithString: title)
            label.font = .systemFont(ofSize: 16, weight: .semibold)
            return label
        }
        if let setup = Bundle.main.resourceURL?.appendingPathComponent("Desktop/macos/setup_desktop.command"),
           FileManager.default.isExecutableFile(atPath: setup.path) {
            row(NSButton(title: "Set up Pip for voice and desktop actions…", target: self, action: #selector(installDesktop)))
        }
        row(heading("Project checkpoint"))
        for (field, title) in [(project, "Project name"), (nextStep, "Next step")] {
            field.placeholderString = title
            field.setAccessibilityLabel(title)
            row(field)
        }
        checkpointButton.target = self
        checkpointButton.action = #selector(saveCheckpoint)
        copyCheckpointButton.target = self
        copyCheckpointButton.action = #selector(copyCheckpoint)
        row(NSStackView(views: [checkpointButton, copyCheckpointButton]), full: false)
        row(heading("Project focus"))
        shortFocus.tag = 25
        longFocus.tag = 50
        for button in [shortFocus, longFocus] {
            button.target = self
            button.action = #selector(startFocus(_:))
            button.setAccessibilityLabel("Start \(button.tag) minutes of focus")
        }
        finishButton.target = self
        finishButton.action = #selector(finishFocus)
        focusLabel.lineBreakMode = .byTruncatingTail
        row(focusLabel)
        row(NSStackView(views: [shortFocus, longFocus, finishButton]), full: false)
        row(heading("Saved items"))
        input.placeholderString = "A note or a link"
        input.setAccessibilityLabel("Note or link to save")
        input.target = self
        input.action = #selector(saveItem)
        row(input)
        saveButton.target = self
        saveButton.action = #selector(saveItem)
        row(saveButton, full: false)
        query.placeholderString = "Search saved items"
        query.setAccessibilityLabel("Search saved items")
        query.delegate = self
        row(query)
        let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("body"))
        column.title = "Saved item"
        results.addTableColumn(column)
        results.headerView = nil
        results.columnAutoresizingStyle = .lastColumnOnlyAutoresizingStyle
        results.dataSource = self
        results.delegate = self
        results.setAccessibilityLabel("Saved items")
        let scroll = NSScrollView()
        scroll.documentView = results
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.heightAnchor.constraint(equalToConstant: 90).isActive = true
        row(scroll)
        removeButton.target = self
        removeButton.action = #selector(confirmRemoval)
        openButton.target = self
        openButton.action = #selector(openLink)
        copyButton.target = self
        copyButton.action = #selector(copyItem)
        let actions = NSStackView(views: [openButton, copyButton, removeButton])
        actions.spacing = 6
        row(actions, full: false)
        feedback.font = .systemFont(ofSize: 12)
        feedback.textColor = .secondaryLabelColor
        row(feedback)
        self.view = host
        do {
            if let checkpoint = try library.checkpoint() {
                project.stringValue = checkpoint.0
                nextStep.stringValue = checkpoint.1
            }
            try reload()
            refreshFocus()
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc func saveCheckpoint() {
        do {
            try library.setCheckpoint(project: project.stringValue, step: nextStep.stringValue)
            feedback.stringValue = "Checkpoint saved on this Mac."
            refreshFocus()
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc private func copyCheckpoint() {
        do {
            guard let (project, step) = try library.checkpoint() else {
                throw LibraryError(message: "Save a checkpoint to copy it.")
            }
            let text = CopiedCheckpoint(project: project, step: step).text
            NSPasteboard.general.clearContents()
            if NSPasteboard.general.setString(text, forType: .string) {
                feedback.stringValue = "Copied. In My Pip on iPhone, tap Paste."
            }
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc private func startFocus(_ sender: NSButton) {
        do {
            let session = try library.startFocus(minutes: sender.tag)
            feedback.stringValue = ""
            refreshFocus()
            if query.stringValue.isEmpty, let related = session.relatedItem(in: items),
               let index = items.firstIndex(where: { $0.id == related.id }) {
                results.selectRowIndexes(IndexSet(integer: index), byExtendingSelection: false)
                results.scrollRowToVisible(index)
                feedback.stringValue = "Selected a saved item for this focus session."
            }
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc private func finishFocus() {
        guard let id = running?.id else { return }
        do {
            try library.finishFocus(id: id)
            feedback.stringValue = "Focus finished."
            refreshFocus()
        } catch { feedback.stringValue = error.localizedDescription }
    }

    func refreshFocus() {
        focusTimer?.invalidate()
        do {
            let now = Date()
            running = try library.activeFocus(now: now)
            let hasCheckpoint = try library.checkpoint() != nil
            copyCheckpointButton.isEnabled = hasCheckpoint
            for button in [shortFocus, longFocus] {
                button.isHidden = running != nil
                button.isEnabled = hasCheckpoint
            }
            finishButton.isHidden = running == nil
            focusLabel.isHidden = running == nil
            guard let session = running else {
                focusTitleChanged?("Pip")
                return
            }
            let seconds = session.deadline.timeIntervalSince(now)
            let minutes = max(1, Int(ceil(seconds / 60)))
            focusLabel.stringValue = "\(minutes) min · \(session.project) · \(session.step)"
            focusLabel.toolTip = focusLabel.stringValue
            focusTitleChanged?("Pip · \(minutes)m")
            let delay = max(0.1, seconds - Double((minutes - 1) * 60))
            let timer = Timer(timeInterval: delay, repeats: false) { [weak self] _ in self?.refreshFocus() }
            focusTimer = timer
            RunLoop.main.add(timer, forMode: .common)
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc func saveItem() {
        do {
            try library.save(input.stringValue)
            input.stringValue = ""
            query.stringValue = ""
            try reload()
            feedback.stringValue = "Saved on this Mac."
        } catch { feedback.stringValue = error.localizedDescription }
    }

    func controlTextDidChange(_ notification: Notification) {
        do { try reload() } catch { feedback.stringValue = error.localizedDescription }
    }

    func reload() throws {
        items = try library.search(query.stringValue)
        results.deselectAll(nil)
        results.reloadData()
        updateSelection()
    }

    func numberOfRows(in tableView: NSTableView) -> Int { items.count }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let text = NSTextField(labelWithString: items[row].text)
        text.lineBreakMode = .byTruncatingTail
        text.toolTip = items[row].text
        return text
    }

    func tableViewSelectionDidChange(_ notification: Notification) {
        updateSelection()
    }

    private var selectedLink: URL? {
        guard items.indices.contains(results.selectedRow),
              let url = URL(string: items[results.selectedRow].text),
              ["http", "https"].contains(url.scheme?.lowercased() ?? ""),
              let host = url.host, !host.isEmpty else { return nil }
        return url
    }

    private func updateSelection() {
        removeButton.isEnabled = items.indices.contains(results.selectedRow)
        copyButton.isEnabled = removeButton.isEnabled
        openButton.isEnabled = selectedLink != nil
    }

    @objc private func openLink() {
        if let url = selectedLink, !NSWorkspace.shared.open(url) { feedback.stringValue = "Could not open this link." }
    }

    @objc private func copyItem() {
        guard items.indices.contains(results.selectedRow) else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(items[results.selectedRow].text, forType: .string)
        feedback.stringValue = "Copied."
    }

    @objc func confirmRemoval() {
        guard items.indices.contains(results.selectedRow) else { return }
        let selected = items[results.selectedRow]
        let alert = NSAlert()
        alert.messageText = "Delete this saved item?"
        alert.informativeText = selected.text
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Delete")
        if alert.runModal() == .alertSecondButtonReturn {
            do {
                try library.remove(selected.id)
                try reload()
                feedback.stringValue = "Item deleted."
            } catch { feedback.stringValue = error.localizedDescription }
        }
    }
}
