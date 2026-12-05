import SwiftUI

@MainActor final class CaptureDelivery: ObservableObject {
    static let shared = CaptureDelivery()
    @Published var pending = 0
    @Published var other = 0
    @Published var refused = 0
    @Published var last: Date?
    @Published var message = ""
    private var working = false

    func refresh() async {
        guard !working else { return }
        working = true
        defer { working = false }
        do {
            let queue = try CaptureQueue.shared()
            if let pair = Bridge.defaults.string(forKey: "pair") {
                do { try await queue.sendPending(pairing: pair); message = "" }
                catch { message = "Delivery pending. Reconnect to the paired laptop to retry." }
            }
            let items = try queue.items()
            let destination = Bridge.destination()
            pending = items.filter { $0.destination == destination }.count
            other = items.count - pending
            refused = queue.refusedCount(destination)
            last = queue.lastDelivery(destination)
        } catch { message = error.localizedDescription }
    }

    func discardRefused() async {
        do { try CaptureQueue.shared().discardRefused(Bridge.destination()) } catch { message = error.localizedDescription }
        await refresh()
    }
}
