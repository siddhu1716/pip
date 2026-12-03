import AppKit

final class Companion: NSViewController, NSTextFieldDelegate, NSTableViewDataSource, NSTableViewDelegate {
    let library: Library
    let input = NSTextField()
    let query = NSSearchField()
    let project = NSTextField()
    let nextStep = NSTextField()
    let results = NSTableView()
    let feedback = NSTextField(wrappingLabelWithString: "")
    let checkpointButton = NSButton(title: "Save checkpoint", target: nil, action: nil)
    let saveButton = NSButton(title: "Save item", target: nil, action: nil)
    let removeButton = NSButton(title: "Delete selected", target: nil, action: nil)
    private(set) var items = [SavedItem]()

    init(library: Library) {
        self.library = library
        super.init(nibName: nil, bundle: nil)
    }
    required init?(coder: NSCoder) { nil }

    override func loadView() {
        let host = NSView(frame: NSRect(x: 0, y: 0, width: 355, height: 460))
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
        row(heading("Project checkpoint"))
        for (field, title) in [(project, "Project name"), (nextStep, "Next step")] {
            field.placeholderString = title
            field.setAccessibilityLabel(title)
            row(field)
        }
        checkpointButton.target = self
        checkpointButton.action = #selector(saveCheckpoint)
        row(checkpointButton, full: false)
        stack.setCustomSpacing(14, after: checkpointButton)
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
        removeButton.isEnabled = false
        row(removeButton, full: false)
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
        } catch { feedback.stringValue = error.localizedDescription }
    }

    @objc func saveCheckpoint() {
        do {
            try library.setCheckpoint(project: project.stringValue, step: nextStep.stringValue)
            feedback.stringValue = "Checkpoint saved on this Mac."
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
        removeButton.isEnabled = false
    }

    func numberOfRows(in tableView: NSTableView) -> Int { items.count }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let text = NSTextField(labelWithString: items[row].text)
        text.lineBreakMode = .byTruncatingTail
        text.toolTip = items[row].text
        return text
    }

    func tableViewSelectionDidChange(_ notification: Notification) {
        removeButton.isEnabled = items.indices.contains(results.selectedRow)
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
