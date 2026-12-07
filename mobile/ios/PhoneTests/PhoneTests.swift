import SwiftUI
import XCTest
@testable import Pip

final class PhoneTests: XCTestCase {
    @MainActor func testDockAndCaptureOnDeviceStorage() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try await checkPhoneOwners(at: root)
        try await checkCaptureRetry(at: root)
        try await checkRefusedCapture(at: root)
    }

    @MainActor func testPairingWithPipDeskOverPinnedHTTPS() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try checkPairingLinks()
        try checkPinnedCertificate()
        try await checkPairing(at: root)
    }

    @MainActor func testChatKeepsCapturesUntilTheLaptopWakes() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try checkChatRules()
        try checkChatHistory(at: root)
        try await checkChatDelivery(at: root)
    }

    /// Sideloading tools re-sign Pip with an app group unique to the tester's Apple ID and leave Info.plist as built.
    func testASideloadedBuildFindsItsAppGroupInTheProvisioningProfile() {
        // An embedded.mobileprovision is a binary CMS envelope around an XML property list.
        func profile(_ entitlements: String) -> Data {
            Data([0x30, 0x80, 0x06, 0x09, 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x07, 0x02, 0xa0, 0x80, 0xff]) + Data("""
                <?xml version="1.0" encoding="UTF-8"?>
                <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
                <plist version="1.0">
                <dict>
                    <key>AppIDName</key><string>Pip</string>
                    <key>DeveloperCertificates</key><array><data>MIIFxjCCBK6gAwIBAgIQ</data></array>
                    <key>Entitlements</key>
                    <dict>
                        <key>application-identifier</key><string>ABCDE12345.app.pip.personal.ABCDE12345</string>
                        \(entitlements)
                        <key>get-task-allow</key><true/>
                    </dict>
                    <key>TeamIdentifier</key><array><string>ABCDE12345</string></array>
                </dict>
                </plist>
                """.utf8) + Data([0x00, 0x00, 0xa0, 0x82, 0x0b, 0x3c, 0x30, 0x82, 0x03, 0x44, 0x80, 0x00])
        }
        let built = "group.app.pip.personal", assigned = "group.app.pip.personal.ABCDE12345"
        let granted = profile("<key>com.apple.security.application-groups</key><array><string>\(assigned)</string><string>group.other</string></array>")
        let none = profile("<key>keychain-access-groups</key><array><string>ABCDE12345.*</string></array>")

        XCTAssertEqual(Bridge.appGroups(inProfile: granted), [assigned, "group.other"])
        XCTAssertEqual(Bridge.appGroups(inProfile: none), [])
        XCTAssertEqual(Bridge.appGroups(inProfile: Data()), [])
        XCTAssertEqual(Bridge.appGroups(inProfile: Data("<?xml version=\"1.0\"?><plist version=\"1.0\"><dict>".utf8)), [])

        func group(_ profile: Data?, containers: Set<String>) -> String {
            Bridge.appGroup(named: built, profile: profile, hasContainer: containers.contains)
        }
        XCTAssertEqual(group(granted, containers: [built, assigned]), built, "Xcode and TestFlight builds keep their group")
        XCTAssertEqual(group(granted, containers: [assigned, "group.other"]), assigned)
        XCTAssertEqual(group(granted, containers: ["group.other"]), "group.other")
        XCTAssertEqual(group(nil, containers: [assigned]), built, "Without a profile, as on the simulator, the built group stays")
        XCTAssertEqual(group(none, containers: [assigned]), built)
        XCTAssertEqual(group(granted, containers: []), built)
    }

    /// The chat, Settings and the Live Activity draw Pip, even where an earlier preview build stored another look.
    @MainActor func testThePortraitIsAlwaysPip() throws {
        Bridge.defaults.set("robot", forKey: "pipLook")
        defer { Bridge.defaults.removeObject(forKey: "pipLook") }
        let renderer = ImageRenderer(content: PipPortrait().frame(width: 200, height: 200))
        renderer.scale = 1
        let image = try XCTUnwrap(renderer.cgImage)
        let context = try XCTUnwrap(CGContext(data: nil, width: 200, height: 200, bitsPerComponent: 8, bytesPerRow: 800,
                                              space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.draw(image, in: CGRect(x: 0, y: 0, width: 200, height: 200))
        let pixels = try XCTUnwrap(context.data).bindMemory(to: UInt8.self, capacity: 200 * 200 * 4)
        // Points in the website's 200 × 200 box, from the top left, and the colour Pip has there.
        let parts: [(Int, Int, Int, String)] = [(60, 140, 0xa9d470, "body"), (140, 140, 0xa9d470, "body"),
                                                (80, 125, 0x15241e, "left eye"), (120, 125, 0x15241e, "right eye"),
                                                (70, 42, 0x2f6b42, "leaf"), (120, 50, 0x63a84d, "light leaf")]
        for (x, y, colour, part) in parts {
            let at = (y * 200 + x) * 4
            let shown = (0..<4).map { Int(pixels[at + $0]) }
            let wanted = [colour >> 16 & 0xff, colour >> 8 & 0xff, colour & 0xff, 255]
            XCTAssert(zip(shown, wanted).allSatisfy { abs($0 - $1) <= 3 }, "Pip's \(part) at \(x), \(y) is \(shown)")
        }
    }
}
