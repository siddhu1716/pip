import AppKit

// Run each phase in a new process on a hosted Mac with a disposable library.
let args = CommandLine.arguments
precondition(args.count == 3)
let folder = URL(fileURLWithPath: args[1], isDirectory: true)
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.finishLaunching()
let pet = Pet(directory: folder)
pet.applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
pet.show()
precondition(pet.isOpen)
let ui = pet.companion!
_ = ui.view
if args[2] == "save" {
    precondition(ui.items.isEmpty)
    precondition(!ui.shortFocus.isEnabled && !ui.copyCheckpointButton.isEnabled)
    ui.input.stringValue = "https://example.org/lamp"
    ui.saveButton.performClick(nil)
    ui.input.stringValue = "Brass hinge prototype"
    ui.saveButton.performClick(nil)
    ui.project.stringValue = "Desk lamp"
    ui.nextStep.stringValue = "Measure the hinge"
    ui.checkpointButton.performClick(nil)
    ui.shortFocus.performClick(nil)
    let active = try ui.library.activeFocus()!
    precondition(active.project == "Desk lamp" && active.step == "Measure the hinge")
    precondition(!ui.finishButton.isHidden && ui.focusLabel.stringValue.contains("25 min"))
    precondition(ui.results.selectedRow >= 0 && ui.items[ui.results.selectedRow].text == "Brass hinge prototype")
    precondition(active.relatedItem(in: [SavedItem(id: 3, text: "The weekend plans")]) == nil)
    let ties = [SavedItem(id: 9, text: "HINGE sketches"), SavedItem(id: 7, text: "Hinge models")]
    precondition(active.relatedItem(in: ties)?.id == 9)
    let repeated = try ui.library.startFocus(minutes: 50)
    precondition(repeated.id == active.id && repeated.deadline == active.deadline)
    precondition(ui.items.count == 2 && ui.input.stringValue.isEmpty)
} else {
    precondition(!ui.finishButton.isHidden)
    ui.finishButton.performClick(nil)
    precondition(try! ui.library.activeFocus() == nil)
    precondition(ui.longFocus.isEnabled && !ui.longFocus.isHidden)
    let old = Date(timeIntervalSince1970: 1000)
    let scheduled = try ui.library.startFocus(minutes: 50, now: old)
    precondition(scheduled.deadline == old.addingTimeInterval(3000))
    let reopened = try Library(directory: folder)
    precondition(try! reopened.activeFocus(now: scheduled.deadline) == nil)
    let new = try ui.library.startFocus(minutes: 25)
    try reopened.finishFocus(id: scheduled.id)
    precondition(try! reopened.activeFocus()?.id == new.id)
    try reopened.finishFocus(id: new.id)
    let portable = CopiedCheckpoint(project: "Desk lamp", step: "Measure the hinge\nRecord 18 mm")
    precondition(CopiedCheckpoint.read(portable.text) == portable)
    precondition(CopiedCheckpoint.read("An ordinary note") == nil)
    precondition(CopiedCheckpoint.read("Pip checkpoint\nProject: Lamp\nNext step: ") == nil)
    precondition(ui.items.count == 2)
    ui.results.selectRowIndexes(IndexSet(integer: 1), byExtendingSelection: false)
    precondition(ui.openButton.isEnabled && ui.copyButton.isEnabled)
    precondition(ui.project.stringValue == "Desk lamp" && ui.nextStep.stringValue == "Measure the hinge")
    ui.query.stringValue = "HINGE"
    ui.controlTextDidChange(Notification(name: NSControl.textDidChangeNotification, object: ui.query))
    precondition(ui.results.numberOfRows == 1 && ui.items[0].text == "Brass hinge prototype")
    let id = ui.items[0].id
    try ui.library.remove(id)
    try ui.reload()
    precondition(ui.items.isEmpty && (try! ui.library.search("")).count == 1)
    ui.input.stringValue = "   "
    ui.saveButton.performClick(nil)
    precondition(ui.feedback.stringValue.contains("Enter"))
}
pet.toggle()
let closeDeadline = Date().addingTimeInterval(3)
while pet.isOpen && Date() < closeDeadline {
    RunLoop.current.run(until: Date().addingTimeInterval(0.02))
}
precondition(!pet.isOpen)
print("Pip Mac preview UI check passed: " + args[2])
