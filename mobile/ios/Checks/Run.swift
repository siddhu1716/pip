import Foundation

@main struct PhoneChecks {
    @MainActor static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try await checkPhoneOwners(at: root)
        try await checkCaptureRetry(at: root)
        try await checkRefusedCapture(at: root)
        try checkPairingLinks()
        try checkPinnedCertificate()
        try await checkPairing(at: root)
        try checkChatRules()
        try checkChatHistory(at: root)
        try await checkChatDelivery(at: root)
        print("Passed independent offline owners, same dock, recovery, relaunch, reconnect, capture retry, refused captures, pairing links, the certificate pin, paired requests and the chat's send rule, history and delivery.")
    }
}
