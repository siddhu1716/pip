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
