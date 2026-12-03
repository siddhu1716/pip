import Foundation

@main struct PhoneChecks {
    @MainActor static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try await checkPhoneOwners(at: root)
        try await checkCaptureRetry(at: root)
        print("Passed independent offline owners, same dock, recovery, relaunch, reconnect and capture retry.")
    }
}
