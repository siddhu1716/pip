import AppKit
import CryptoKit
import XCTest

@MainActor
final class DeskUITests: XCTestCase {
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
            return node.children.contains { includesText($0) }
        }

        let window = app.windows["Pip Desk"]
        let deadline = Date(timeIntervalSinceNow: 15)
        repeat {
            if let snapshot = try? window.snapshot(), includesText(snapshot) { return }
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.2))
        } while Date() < deadline
        XCTFail("Missing \(text) in \(app.debugDescription)")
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
        let project = "Desk lamp"
        let reason = "Remember the brass retaining hinge"
        let app = XCUIApplication(url: appURL)
        app.launch()
        defer { app.terminate() }
        let installed = try XCTUnwrap(NSWorkspace.shared.frontmostApplication?.bundleURL)
        XCTAssertEqual(installed.resolvingSymlinksInPath().path, appURL.resolvingSymlinksInPath().path)

        try control(app, types: [.button], names: ["Choose screenshot"]).click()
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
        _ = try control(app, types: [.button], names: ["Change screenshot"])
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
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 10))
        try FileManager.default.moveItem(at: source, to: source.deletingLastPathComponent().appendingPathComponent("moved.png"))
        // Relaunch the installed executable with outbound IP connections denied for
        // this process. Launch Services, XCTest and the host runner stay online.
        let offline = Process()
        offline.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
        offline.arguments = ["-f", try XCTUnwrap(paths["policy"]),
                             try XCTUnwrap(Bundle(url: appURL)?.executableURL).path]
        try offline.run()
        defer { if offline.isRunning { offline.terminate() } }
        XCTAssertTrue(app.windows["Pip Desk"].firstMatch.waitForExistence(timeout: 20), "The installed app did not relaunch offline")
        app.activate()
        XCTAssertEqual(NSWorkspace.shared.frontmostApplication?.processIdentifier, offline.processIdentifier,
                       "XCTest must drive the offline process")
        let search = try control(app, types: [.searchField, .textField], names: ["Search saved screenshots", "Search by reason, project or filename"])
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
