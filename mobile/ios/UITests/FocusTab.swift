import XCTest

/// Dock focus needs the NFC and Screen Time entitlements, which a free Apple ID can't sign. The sideload build says so instead.
final class FocusTab: XCTestCase {
    @MainActor func testFocusOffersTheDockOnlyWhereTheBuildCanUseIt() {
        let app = XCUIApplication()
        app.launch()
        let tab = app.tabBars.buttons["Focus"]
        XCTAssert(tab.waitForExistence(timeout: 60), "Pip's Focus tab didn't appear")
        tab.tap()
        let scan = app.buttons["Scan dock to start focus"]
        #if PIP_SIDELOAD
        XCTAssert(app.staticTexts["Focus with the Pip dock needs the App Store version of Pip."].waitForExistence(timeout: 20))
        XCTAssertFalse(scan.exists, "The sideload build offers a dock scan")
        XCTAssertFalse(app.buttons["Allow Screen Time access"].exists, "The sideload build asks for Screen Time")
        #else
        XCTAssert(scan.waitForExistence(timeout: 20), "Focus has no dock scan")
        #endif
    }
}
