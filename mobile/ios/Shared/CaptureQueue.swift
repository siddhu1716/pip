import Foundation
import Darwin

struct PhoneCapture: Codable {
    let id: UUID
    let destination: String
    let type: String
    let reason: String
    let created: Date
}

struct CaptureQueue {
    let root: URL
    static func shared() throws -> Self {
        guard let group = Bundle.main.object(forInfoDictionaryKey: "PipAppGroup") as? String,
              let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else {
            throw PhoneError.message("Pip’s shared storage is unavailable. Check the app group on this build.")
        }
        return Self(root: container.appendingPathComponent("PhoneCaptures", isDirectory: true))
    }

    private func prepare() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        var url = root
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try url.setResourceValues(values)
    }

    @discardableResult
    func enqueue(_ data: Data, type: String, reason: String, destination: String?) throws -> UUID {
        guard let destination else { throw PhoneError.message("Pair Pip with your laptop first.") }
        let limit = type.hasPrefix("image/") ? 16 * 1024 * 1024 : type.hasPrefix("video/") ? 64 * 1024 * 1024 : 262144
        guard !data.isEmpty, data.count <= limit, reason.utf8.count <= 4096 else {
            throw PhoneError.message("The capture or its reason is too large or empty.")
        }
        if type == "text/plain" {
            let text = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            guard !text.isEmpty && text.count <= 65536 else { throw PhoneError.message("Send between 1 and 65,536 characters.") }
        }
        try prepare()
        let item = PhoneCapture(id: UUID(), destination: destination, type: type, reason: reason, created: Date())
        let stage = root.appendingPathComponent(".stage-" + item.id.uuidString)
        try FileManager.default.createDirectory(at: stage, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: stage) }
        try data.write(to: stage.appendingPathComponent("body"))
        try JSONEncoder().encode(item).write(to: stage.appendingPathComponent("item.json"))
        try FileManager.default.moveItem(at: stage, to: folder(item))
        return item.id
    }

    func contains(_ id: UUID) -> Bool {
        FileManager.default.fileExists(atPath: root.appendingPathComponent(id.uuidString).path)
    }

    private var refusedFolder: URL { root.appendingPathComponent("Refused", isDirectory: true) }

    func refused(_ id: UUID) -> Bool {
        FileManager.default.fileExists(atPath: refusedFolder.appendingPathComponent(id.uuidString).path)
    }

    private func refusedItems(_ destination: String?) -> [URL] {
        guard let destination,
              let folders = try? FileManager.default.contentsOfDirectory(at: refusedFolder, includingPropertiesForKeys: nil) else { return [] }
        return folders.filter { folder in
            let item = try? JSONDecoder().decode(PhoneCapture.self, from: Data(contentsOf: folder.appendingPathComponent("item.json")))
            return item?.destination == destination
        }
    }

    func refusedCount(_ destination: String?) -> Int { refusedItems(destination).count }

    func discardRefused(_ destination: String?) throws {
        for folder in refusedItems(destination) { try FileManager.default.removeItem(at: folder) }
    }

    /// Removes one capture the laptop refused. A capture that is still waiting stays.
    func discard(_ id: UUID) throws {
        guard refused(id) else { return }
        try FileManager.default.removeItem(at: refusedFolder.appendingPathComponent(id.uuidString))
    }

    private func folder(_ item: PhoneCapture) -> URL { root.appendingPathComponent(item.id.uuidString) }

    func items() throws -> [PhoneCapture] {
        try prepare()
        return try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)
            .filter { UUID(uuidString: $0.lastPathComponent) != nil }
            .compactMap { directory in
                do { return try JSONDecoder().decode(PhoneCapture.self, from: Data(contentsOf: directory.appendingPathComponent("item.json"))) }
                catch let error as CocoaError where error.code == .fileReadNoSuchFile { return nil }
            }
            .sorted { $0.created < $1.created }
    }

    func lastDelivery(_ destination: String?) -> Date? {
        guard let destination else { return nil }
        let data = try? Data(contentsOf: root.appendingPathComponent(".last-" + destination))
        return data.flatMap { try? JSONDecoder().decode(Date.self, from: $0) }
    }

    /// The app and share extension can both retry. Only the sender holding the lock removes acknowledged files.
    func deliver(to destination: String, send: (PhoneCapture, Data) async throws -> Void) async throws {
        try prepare()
        let fd = open(root.appendingPathComponent(".delivery-lock").path, O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { throw PhoneError.message("Could not open the pending captures.") }
        defer { close(fd) }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else {
            if errno == EWOULDBLOCK { return }
            throw PhoneError.message("Could not lock the pending captures for delivery.")
        }
        for item in try items() where item.destination == destination {
            try Task.checkCancellation()
            let data = try Data(contentsOf: folder(item).appendingPathComponent("body"), options: .mappedIfSafe)
            do { try await send(item, data) }
            catch is CaptureRefused {
                // Retrying cannot succeed. Set the capture aside so the ones after it still reach the laptop.
                try FileManager.default.createDirectory(at: refusedFolder, withIntermediateDirectories: true)
                try FileManager.default.moveItem(at: folder(item), to: refusedFolder.appendingPathComponent(item.id.uuidString))
                continue
            }
            try JSONEncoder().encode(Date()).write(to: root.appendingPathComponent(".last-" + destination), options: .atomic)
            try FileManager.default.removeItem(at: folder(item))
        }
    }

    func sendPending(pairing: Pairing) async throws {
        try await deliver(to: pairing.destination) { item, data in
            try await Bridge.capture(data, type: item.type, note: item.reason, pairing: pairing, timeout: 8)
        }
    }
}
