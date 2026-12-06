import CoreGraphics
import Darwin
import Foundation
import ImageIO

/// One line in the chat with Pip. An outgoing capture keeps its queue ID, so the chat can show where it is.
struct ChatEntry: Codable, Identifiable, Equatable {
    enum Sender: String, Codable { case me, pip }
    enum Media: String, Codable { case image, video }
    enum Delivery: String, Codable { case waiting, delivered, refused }
    enum Action: String, Codable { case pair }

    var id = UUID()
    var sender: Sender
    var text: String
    /// The host of the first web link in the text.
    var link: String?
    var media: Media?
    /// The attachment's size in bytes.
    var size: Int?
    /// The file name of a photo's small JPEG, kept beside the history.
    var thumbnail: String?
    var capture: UUID?
    var delivery: Delivery?
    var action: Action?

    static func reply(_ text: String, action: Action? = nil) -> Self { Self(sender: .pip, text: text, action: action) }
}

/// What the chat with Pip says and does. The Android app uses the same words.
enum ChatRule {
    static let pairFirst = "Pair Pip with your laptop first."
    static let asleep = "Your laptop seems to be asleep. Ask again when it’s awake. Anything you send will wait for it."

    /// Send needs words or an attachment.
    static func canSend(_ text: String, attached: Bool) -> Bool {
        attached || !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// Words ending in a question mark, with nothing attached, ask the laptop and are never queued. Anything else is saved.
    static func isQuestion(_ text: String, attached: Bool) -> Bool {
        !attached && text.trimmingCharacters(in: .whitespacesAndNewlines).hasSuffix("?")
    }

    /// The one status line under Pip's name.
    static func status(laptop: String?, sending: Bool, waiting: Int, stalled: Bool, contacted: Bool) -> String {
        guard let laptop else { return "Not paired · Tap to pair" }
        if sending { return "Sending to \(laptop)…" }
        if waiting > 0 && stalled { return "\(waiting) waiting · sends when \(laptop) is awake" }
        return contacted ? "Connected to \(laptop)" : "Paired with \(laptop)"
    }

    static func delivered(_ count: Int, to laptop: String) -> String {
        "Delivered \(count) \(count == 1 ? "save" : "saves") to \(laptop)."
    }

    /// The host of the first web link, shown under the message.
    static func linkHost(_ text: String) -> String? {
        guard let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue),
              let url = detector.firstMatch(in: text, options: [], range: NSRange(text.startIndex..., in: text))?.url,
              ["http", "https"].contains(url.scheme?.lowercased() ?? "") else { return nil }
        return url.host
    }

    /// A small JPEG of a photo for the chat, made without decoding the whole picture.
    static func thumbnail(_ data: Data, side: Int = 660) -> Data? {
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                        kCGImageSourceCreateThumbnailWithTransform: true,
                                        kCGImageSourceThumbnailMaxPixelSize: side]
        let quality: [CFString: Any] = [kCGImageDestinationLossyCompressionQuality: 0.8]
        let output = NSMutableData()
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary),
              let destination = CGImageDestinationCreateWithData(output as CFMutableData, "public.jpeg" as CFString, 1, nil)
        else { return nil }
        CGImageDestinationAddImage(destination, image, quality as CFDictionary)
        return CGImageDestinationFinalize(destination) ? output as Data : nil
    }

    /// Asks the paired laptop. Pip Desk searches its saves; a laptop that offers "ask" answers in words.
    /// Returns what Pip says and whether the laptop answered.
    static func answer(_ question: String, pairing: Pairing) async -> (reply: String, reached: Bool) {
        let route = pairing.offers("ask") ? "ask" : "search"
        do {
            let reply = try await Bridge.answer(route, question, pairing: pairing, timeout: route == "ask" ? 145 : 15)
            return (reply, true)
        } catch let error as PairingRemoved {
            return (error.localizedDescription, false)
        } catch PhoneError.message(let text) {
            return (text, true)
        } catch is URLError {
            return (asleep, false)
        } catch {
            return ("Your laptop couldn’t answer that. Try again.", false)
        }
    }
}

extension Pairing {
    /// How the chat names this laptop.
    var displayName: String { name.isEmpty ? "your laptop" : name }
}

/// The chat with Pip, kept in the app group so Save to Pip can add what it sends. It keeps the newest 200 lines.
struct ChatHistory {
    static let limit = 200
    let root: URL

    static func shared() throws -> Self {
        guard let group = Bundle.main.object(forInfoDictionaryKey: "PipAppGroup") as? String,
              let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else {
            throw PhoneError.message("Pip’s shared storage is unavailable. Check the app group on this build.")
        }
        return Self(root: container.appendingPathComponent("PhoneChat", isDirectory: true))
    }

    private var file: URL { root.appendingPathComponent("history.json") }

    func entries() -> [ChatEntry] {
        guard let data = try? Data(contentsOf: file) else { return [] }
        return (try? JSONDecoder().decode([ChatEntry].self, from: data)) ?? []
    }

    func thumbnail(_ entry: ChatEntry) -> URL? { entry.thumbnail.map { root.appendingPathComponent($0) } }

    /// Adds a line. A photo's thumbnail is kept beside the history.
    @discardableResult
    func append(_ entry: ChatEntry, thumbnail: Data? = nil) throws -> ChatEntry {
        var entry = entry
        try change { lines in
            if let thumbnail {
                let name = entry.id.uuidString + ".jpg"
                try thumbnail.write(to: root.appendingPathComponent(name), options: .atomic)
                entry.thumbnail = name
            }
            lines.append(entry)
        }
        return entry
    }

    func remove(_ id: UUID) throws {
        try change { lines in lines.removeAll { $0.id == id } }
    }

    /// Marks waiting captures delivered or refused, and drops the lines of refused captures that were removed.
    func reconcile(_ queue: CaptureQueue) throws {
        try change { lines in
            for index in lines.indices where lines[index].delivery == .waiting {
                guard let id = lines[index].capture else { continue }
                if queue.refused(id) { lines[index].delivery = .refused }
                else if !queue.contains(id) { lines[index].delivery = .delivered }
            }
            lines.removeAll { line in line.delivery == .refused && line.capture.map(queue.refused) == false }
        }
    }

    private func marker(_ destination: String) -> URL { root.appendingPathComponent(".stalled-" + destination) }

    /// The last attempt to reach this laptop failed while captures waited for it.
    func stalled(_ destination: String) -> Bool { FileManager.default.fileExists(atPath: marker(destination).path) }

    /// Sends the captures waiting for this laptop, oldest first, then updates their lines.
    /// After a failed attempt, the pass that empties the queue says once how many saves arrived.
    func deliver(_ queue: CaptureQueue, pairing: Pairing) async throws {
        let destination = pairing.destination
        let waiting = try queue.items().filter { $0.destination == destination }.map(\.id)
        do {
            try await queue.sendPending(pairing: pairing)
        } catch {
            try? prepare()
            FileManager.default.createFile(atPath: marker(destination).path, contents: nil)
            try? reconcile(queue)
            throw error
        }
        try reconcile(queue)
        // The app and Save to Pip can both finish a pass. Only the one that removes the marker announces it.
        guard try queue.items().allSatisfy({ $0.destination != destination }),
              (try? FileManager.default.removeItem(at: marker(destination))) != nil else { return }
        let arrived = waiting.filter { !queue.contains($0) && !queue.refused($0) }.count
        if arrived > 0 { try append(.reply(ChatRule.delivered(arrived, to: pairing.displayName))) }
    }

    private func prepare() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        var url = root
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try url.setResourceValues(values)
    }

    /// Reads, edits and writes the history under a lock, so the app and Save to Pip can both add lines.
    private func change(_ edit: (inout [ChatEntry]) throws -> Void) throws {
        try prepare()
        let fd = open(root.appendingPathComponent(".lock").path, O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { throw PhoneError.message("Pip couldn’t open its chat history.") }
        defer { close(fd) }
        guard flock(fd, LOCK_EX) == 0 else { throw PhoneError.message("Pip couldn’t open its chat history.") }
        let before = entries()
        var lines = before
        try edit(&lines)
        lines = Array(lines.suffix(Self.limit))
        guard lines != before else { return }
        try JSONEncoder().encode(lines).write(to: file, options: .atomic)
        let kept = Set(lines.map(\.id))
        for line in before where !kept.contains(line.id) {
            if let old = thumbnail(line) { try? FileManager.default.removeItem(at: old) }
        }
    }
}
