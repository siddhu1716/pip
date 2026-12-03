import AppKit
import CryptoKit
import XCTest

@MainActor
final class DeskUITests: XCTestCase {
    private func control(_ app: XCUIApplication, types: [XCUIElement.ElementType], names: [String]) throws -> XCUIElement {
        let wanted = NSPredicate(format: "elementType IN %@ AND (identifier IN %@ OR label IN %@ OR title IN %@ OR placeholderValue IN %@)",
                                 types.map { NSNumber(value: $0.rawValue) }, names, names, names, names)
        let match = app.descendants(matching: .any).matching(wanted).firstMatch
        XCTAssertTrue(match.waitForExistence(timeout: 15), "Missing \(names.joined(separator: " / ")) in \(app.debugDescription)")
        return match
    }

    private func textVisible(_ text: String, in app: XCUIApplication) {
        let named = NSPredicate(format: "label == %@ OR title == %@ OR value == %@", text, text, text)
        let match = app.descendants(matching: .any).matching(named).firstMatch
        XCTAssertTrue(match.waitForExistence(timeout: 15), "Missing \(text) in \(app.debugDescription)")
    }

    func testSaveRestartSearchAndOpenOriginal() throws {
        continueAfterFailure = false
        let config = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "Scenario", withExtension: "plist"))
        let paths = try PropertyListDecoder().decode([String: String].self, from: Data(contentsOf: config))
        let appURL = URL(fileURLWithPath: try XCTUnwrap(paths["app"]))
        let source = URL(fileURLWithPath: try XCTUnwrap(paths["source"]))
        let evidence = URL(fileURLWithPath: try XCTUnwrap(paths["evidence"]))
        let bytes = try Data(contentsOf: source)
        let digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        let project = "Reading lamp"
        let reason = "Remember the brass retaining hinge"
        let app = XCUIApplication(url: appURL)
        app.launch()
        defer { app.terminate() }
        let installed = try XCTUnwrap(NSRunningApplication(processIdentifier: app.processID)?.bundleURL)
        XCTAssertEqual(installed.resolvingSymlinksInPath().path, appURL.resolvingSymlinksInPath().path)

        try control(app, types: [.button], names: ["Choose screenshot"]).click()
        let openButton = app.buttons["Open"].firstMatch
        XCTAssertTrue(openButton.waitForExistence(timeout: 15), app.debugDescription)
        app.typeKey("g", modifierFlags: [.command, .shift])
        app.typeText(source.path)
        app.typeKey(.return, modifierFlags: [])
        let enabled = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == true"), object: openButton)
        XCTAssertEqual(XCTWaiter.wait(for: [enabled], timeout: 10), .completed, app.debugDescription)
        openButton.click()
        textVisible(source.lastPathComponent, in: app)
        let field = try control(app, types: [.textField, .comboBox], names: ["Project", "project", "e.g. Desk lamp"])
        field.click()
        field.typeText(project)
        let note = try control(app, types: [.textView, .textField], names: ["Why I saved this", "reason", "What will you want to remember?"])
        note.click()
        note.typeText(reason)
        try control(app, types: [.button], names: ["Save screenshot"]).click()
        textVisible("Saved \(source.lastPathComponent) to \(project).", in: app)

        app.terminate()
        try FileManager.default.moveItem(at: source, to: source.deletingLastPathComponent().appendingPathComponent("moved.png"))
        app.launch()
        let search = try control(app, types: [.searchField, .textField], names: ["Search saved screenshots", "Search by reason, project or filename"])
        search.click()
        search.typeText("unmatched spaceflight")
        textVisible("No matching screenshots", in: app)
        search.typeKey("a", modifierFlags: .command)
        search.typeText("brass retaining hinge")
        for text in [reason, project, source.lastPathComponent, "Desktop file picker", "Matched reason"] {
            textVisible(text, in: app)
        }
        let window = app.windows["Pip Desk"].firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 10))
        try window.screenshot().pngRepresentation.write(to: evidence.appendingPathComponent("macos-desk.png"))
        let original = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/app.pipcompanion.desk/originals/\(digest).png")
        let viewerURL = try XCTUnwrap(NSWorkspace.shared.urlForApplication(toOpen: source.deletingLastPathComponent().appendingPathComponent("moved.png")))
        try control(app, types: [.button], names: ["Open original"]).click()
        let viewer = XCUIApplication(url: viewerURL)
        let document = viewer.windows.matching(NSPredicate(format: "title CONTAINS %@ OR label CONTAINS %@", digest, digest)).firstMatch
        XCTAssertTrue(document.waitForExistence(timeout: 20), "The PNG viewer did not open the managed original. \(viewer.debugDescription)")
        XCTAssertEqual(try Data(contentsOf: original), bytes)
    }
}
