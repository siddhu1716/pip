import AppKit
import XCTest

@MainActor
final class DeskUITests: XCTestCase {
    private let project = "Desk lamp"
    private let reason = "Remember the brass retaining hinge"

    private struct Scenario: Decodable {
        let app: String
        let source: String
        let digest: String
    }

    private func scenario() throws -> Scenario {
        let config = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "Scenario", withExtension: "plist"))
        return try PropertyListDecoder().decode(Scenario.self, from: Data(contentsOf: config))
    }

    private func control(_ app: XCUIApplication, types: [XCUIElement.ElementType], names: [String]) throws -> XCUIElement {
        let wanted = NSPredicate(format: "elementType IN %@ AND (identifier IN %@ OR label IN %@ OR title IN %@ OR placeholderValue IN %@)",
                                 types.map { NSNumber(value: $0.rawValue) }, names, names, names, names)
        let match = app.windows["Pip Desk"].descendants(matching: .any).matching(wanted).firstMatch
        XCTAssertTrue(match.waitForExistence(timeout: 15), "Missing \(names.joined(separator: " / ")) in \(app.debugDescription)")
        return match
    }

    private func textVisible(_ text: String, in app: XCUIApplication) {
        // WebKit exposes text in labels, titles and string values. Scrollbars
        // also appear in this tree, and their numeric values cannot be searched.
        @MainActor func includesText(_ node: any XCUIElementSnapshot) -> Bool {
            if node.label.contains(text) || node.title.contains(text) || (node.value as? String)?.contains(text) == true {
                return true
            }
            // WKWebView can present "Matched " and "reason" as adjacent static
            // text nodes. Only combine siblings within the same parent.
            var adjacent: [String] = []
            for child in node.children {
                if includesText(child) { return true }
                if child.elementType == .staticText, let value = child.value as? String {
                    adjacent.append(value.trimmingCharacters(in: .whitespacesAndNewlines))
                    if adjacent.joined(separator: " ").contains(text) { return true }
                } else {
                    adjacent.removeAll()
                }
            }
            return false
        }

        let window = app.windows["Pip Desk"]
        let deadline = Date(timeIntervalSinceNow: 15)
        repeat {
            if let snapshot = try? window.snapshot(), includesText(snapshot) { return }
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.2))
        } while Date() < deadline
        XCTFail("Missing \(text) in \(app.debugDescription)")
    }

    func testSaveAndQuit() throws {
        continueAfterFailure = false
        let paths = try scenario()
        let appURL = URL(fileURLWithPath: paths.app)
        let source = URL(fileURLWithPath: paths.source)
        let app = XCUIApplication(url: appURL)
        app.launch()
        defer { app.terminate() }
        let installed = try XCTUnwrap(NSWorkspace.shared.frontmostApplication?.bundleURL)
        XCTAssertEqual(installed.resolvingSymlinksInPath().path, appURL.resolvingSymlinksInPath().path)

        try control(app, types: [.button], names: ["Add a screenshot"]).click()
        let openButton = app.buttons["Open"].firstMatch
        XCTAssertTrue(openButton.waitForExistence(timeout: 15), app.debugDescription)
        app.typeKey("g", modifierFlags: [.command, .shift])
        app.typeText(source.path)
        app.typeKey(.return, modifierFlags: [])
        let enabled = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == true"), object: openButton)
        XCTAssertEqual(XCTWaiter.wait(for: [enabled], timeout: 10), .completed, app.debugDescription)
        // Return is the native panel's default Open action. A global Open button
        // can instead be the matching, non-clickable Touch Bar command.
        app.typeKey(.return, modifierFlags: [])
        // Choosing the file saves it at once. A note follows on the saved item.
        textVisible("Saved \(source.lastPathComponent).", in: app)
        try control(app, types: [.button], names: ["Add a note"]).click()
        let note = try control(app, types: [.textView, .textField], names: ["Why I saved this", "What will you want to remember?"])
        note.click()
        note.typeText(reason)
        let field = try control(app, types: [.textField, .comboBox], names: ["Project", "e.g. Desk lamp"])
        field.click()
        field.typeText(project)
        try control(app, types: [.button], names: ["Save note"]).click()
        textVisible(reason, in: app)
        textVisible(project, in: app)
        try control(app, types: [.checkBox, .button], names: ["Assistant options"]).click()
        let command = try control(app, types: [.textField], names: ["Ask Pip", "pip-command", "Open VS Code"])
        command.click()
        command.typeText("save a note Remember the desk test")
        try control(app, types: [.button], names: ["Ask"]).click()
        textVisible("Note saved.", in: app)

        app.terminate()
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 10))
    }

    func testSearchAndOpenOriginal() throws {
        continueAfterFailure = false
        let paths = try scenario()
        let source = URL(fileURLWithPath: paths.source)
        let app = XCUIApplication(url: URL(fileURLWithPath: paths.app))
        app.launch()
        defer { app.terminate() }
        let installed = try XCTUnwrap(NSWorkspace.shared.frontmostApplication?.bundleURL)
        XCTAssertEqual(installed.resolvingSymlinksInPath().path, paths.app)
        XCTAssertTrue(app.windows["Pip Desk"].firstMatch.waitForExistence(timeout: 20), app.debugDescription)
        try control(app, types: [.checkBox, .button], names: ["My day"]).click()
        textVisible("Remember the desk test", in: app)
        try control(app, types: [.checkBox, .button], names: ["Home"]).click()
        let search = try control(app, types: [.searchField, .textField], names: ["Search saved screenshots", "Search words, notes, projects or file names"])
        search.click()
        search.typeText("missing search result")
        textVisible("No matching screenshots", in: app)
        search.typeKey("a", modifierFlags: .command)
        search.typeText("retaining hinge")
        for text in [reason, project, source.lastPathComponent, "Desktop file picker", "Matched reason"] {
            textVisible(text, in: app)
        }
        let window = app.windows["Pip Desk"].firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 10))
        let capture = XCTAttachment(data: window.screenshot().pngRepresentation, uniformTypeIdentifier: "public.png")
        capture.name = "macos-desk"
        capture.lifetime = .keepAlways
        add(capture)
        let viewerURL = try XCTUnwrap(NSWorkspace.shared.urlForApplication(toOpen: source.deletingLastPathComponent().appendingPathComponent("moved.png")))
        try control(app, types: [.button], names: ["Open original"]).click()
        let viewer = XCUIApplication(url: viewerURL)
        let document = viewer.windows.matching(NSPredicate(format: "title CONTAINS %@ OR label CONTAINS %@", paths.digest, paths.digest)).firstMatch
        XCTAssertTrue(document.waitForExistence(timeout: 20), "The PNG viewer did not open the managed original. \(viewer.debugDescription)")
    }
}
