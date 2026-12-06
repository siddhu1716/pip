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
}
