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
            let pairing = Bridge.pairing
            if let pairing {
                do { try await queue.sendPending(pairing: pairing); message = "" }
                catch { message = error is PairingRemoved ? error.localizedDescription : "Delivery pending. Reconnect to the paired laptop to retry." }
            }
            let items = try queue.items()
            let destination = pairing?.destination
            pending = items.filter { $0.destination == destination }.count
            other = items.count - pending
            refused = queue.refusedCount(destination)
            last = queue.lastDelivery(destination)
        } catch { message = error.localizedDescription }
    }

    func discardRefused() async {
        do { try CaptureQueue.shared().discardRefused(Bridge.pairing?.destination) } catch { message = error.localizedDescription }
        await refresh()
    }
}
