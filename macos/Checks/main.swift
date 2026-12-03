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
    ui.input.stringValue = "https://example.org/lamp"
    ui.saveButton.performClick(nil)
    ui.input.stringValue = "Brass hinge prototype"
    ui.saveButton.performClick(nil)
    ui.project.stringValue = "Desk lamp"
    ui.nextStep.stringValue = "Measure the hinge"
    ui.checkpointButton.performClick(nil)
    precondition(ui.items.count == 2 && ui.input.stringValue.isEmpty)
} else {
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
