import BackgroundTasks
import SwiftUI

/// Sends waiting captures to the paired laptop and keeps the chat with Pip.
@MainActor final class CaptureDelivery: ObservableObject {
    static let shared = CaptureDelivery()
    @Published var pending = 0
    @Published var other = 0
    @Published var refused = 0
    @Published var last: Date?
    @Published var message = ""
    /// The chat with Pip, oldest first.
    @Published private(set) var entries = [ChatEntry]()
    /// The captures in the attempt under way.
    @Published private(set) var sending = Set<UUID>()
    /// The last attempt to reach the paired laptop failed while captures waited.
    @Published private(set) var stalled = false
    /// The paired laptop answered since Pip opened, and hasn't failed since.
    @Published private(set) var contacted = false
    private let history = try? ChatHistory.shared()
    private var working = false
    private var again = false
    private var removed = false

    init() { entries = history?.entries() ?? [] }

    func thumbnail(_ entry: ChatEntry) -> URL? { history?.thumbnail(entry) }

    /// Shows a line in the chat and keeps it in the history.
    func say(_ entry: ChatEntry, thumbnail: Data? = nil) {
        if let history, (try? history.append(entry, thumbnail: thumbnail)) != nil {
            entries = history.entries()
        } else {
            entries.append(entry)
        }
    }

    /// The laptop's reply to a question, or why there isn't one.
    func heard(_ reply: String, reached: Bool) {
        if reached { contacted = true }
        say(.reply(reply))
    }

    /// Keeps a capture on this iPhone before any attempt to send it, shows it as waiting, then starts delivery.
    func capture(_ note: String, attachment: Attachment?, pairing: Pairing) throws {
        let queue = try CaptureQueue.shared()
        if let attachment {
            let id = try queue.enqueue(attachment.data, type: attachment.type, reason: note, destination: pairing.destination)
            say(ChatEntry(sender: .me, text: note, media: attachment.isVideo ? .video : .image, size: attachment.data.count,
                          capture: id, delivery: .waiting),
                thumbnail: attachment.isVideo ? nil : ChatRule.thumbnail(attachment.data))
        } else {
            let id = try queue.enqueue(Data(note.utf8), type: "text/plain", reason: "", destination: pairing.destination)
            say(ChatEntry(sender: .me, text: note, link: ChatRule.linkHost(note), capture: id, delivery: .waiting))
        }
        Task { await refresh() }
    }

    /// Sends what waits for the paired laptop. A call during a pass asks for one more, so a new capture goes at once.
    func refresh() async {
        guard !working else { again = true; return }
        working = true
        repeat {
            again = false
            await pass()
        } while again && !Task.isCancelled
        working = false
        schedule()
    }

    /// The background refresh iOS runs while captures wait. Each send times out after 8 seconds,
    /// and iOS cancels the pass when its time is up. The pass schedules the next one if captures still wait.
    static func background() async { await shared.refresh() }

    /// While captures wait for the paired laptop, asks iOS to wake Pip later to send them. Nothing is scheduled otherwise.
    func schedule() {
        guard pending > 0 else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: Bridge.deliveryTask)
            return
        }
        let request = BGAppRefreshTaskRequest(identifier: Bridge.deliveryTask)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }

    /// Removes a capture the laptop couldn't save, and its line.
    func remove(_ entry: ChatEntry) async {
        do {
            if let id = entry.capture { try CaptureQueue.shared().discard(id) }
            try history?.remove(entry.id)
        } catch { message = error.localizedDescription }
        reload()
        await refresh()
    }

    func discardRefused() async {
        do { try CaptureQueue.shared().discardRefused(Bridge.pairing?.destination) } catch { message = error.localizedDescription }
        reload()
        await refresh()
    }

    private func pass() async {
        do {
            let queue = try CaptureQueue.shared()
            guard let history else { throw PhoneError.message("Pip’s shared storage is unavailable. Check the app group on this build.") }
            let pairing = Bridge.pairing
            try update(queue, history, pairing)
            guard let pairing, pending > 0 else { return }
            sending = try Set(queue.items().filter { $0.destination == pairing.destination }.map(\.id))
            do {
                try await history.deliver(queue, pairing: pairing)
                message = ""
                contacted = true
                removed = false
            } catch let error as PairingRemoved {
                contacted = false
                message = error.localizedDescription
                // Say it once, with a way to pair again, rather than on every retry.
                if !removed { say(.reply(message, action: .pair)) }
                removed = true
            } catch {
                contacted = false
                message = "Delivery pending. Reconnect to the paired laptop to retry."
            }
            sending = []
            try update(queue, history, pairing)
        } catch { message = error.localizedDescription }
    }

    private func reload() {
        guard let history, let queue = try? CaptureQueue.shared() else { return }
        try? update(queue, history, Bridge.pairing)
    }

    /// Reads the queue and the chat as they are now, including lines Save to Pip added.
    private func update(_ queue: CaptureQueue, _ history: ChatHistory, _ pairing: Pairing?) throws {
        try history.reconcile(queue)
        let lines = history.entries()
        if lines != entries { entries = lines }
        let items = try queue.items()
        let destination = pairing?.destination
        pending = items.filter { $0.destination == destination }.count
        other = items.count - pending
        refused = queue.refusedCount(destination)
        last = queue.lastDelivery(destination)
        stalled = destination.map(history.stalled) ?? false
    }
}
