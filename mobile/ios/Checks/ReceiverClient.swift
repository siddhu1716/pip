import Foundation

/// Runs the iPhone's pairing, capture and search code against a real Pip Desk receiver over pinned TLS.
/// mobile/ios/Checks/https_pairing.py starts the receiver, passes its pairing link and checks the laptop's library.
@main struct ReceiverClient {
    @MainActor static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1]), link = CommandLine.arguments[2]
        func check(_ ok: Bool, _ failure: String) throws { if !ok { throw PhoneError.message(failure) } }
        let store = MemoryPairingStore()

        // A link naming another certificate fails during the TLS handshake, before its one-time code is sent.
        let fingerprint = try PairingLink.read(link).fingerprint
        let forged = link.replacingOccurrences(of: fingerprint, with: String(repeating: "0", count: 64))
        try check(forged != link, "The pairing link has no fingerprint to replace.")
        do {
            _ = try await Bridge.pair(forged, store: store)
            throw PhoneError.message("Paired although the laptop's certificate differs from the link.")
        } catch let error as URLError where error.code == .cancelled {}
        try check(store.pairing == nil, "A refused laptop was kept.")
        // The same one-time code still pairs, so the refused attempt never reached the laptop.
        let pairing = try await Bridge.pair(link, store: store)
        try check(store.pairing == pairing && pairing.features == ["capture", "search", "approve"], "Pip Desk offered \(pairing.features).")

        let queue = CaptureQueue(root: root)
        let png = Data(base64Encoded: "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAECAIAAADJUWIXAAAAEklEQVR4nGNkaGBABkwoPMJ8ACBAAIjhWxzpAAAAAElFTkSuQmCC")!
        try queue.enqueue(png, type: "image/png", reason: "Measure the sleeve", destination: pairing.destination)
        try queue.enqueue(Data("https://example.org/brass-hinge\nFit the lamp".utf8), type: "text/plain", reason: "",
                          destination: pairing.destination)
        try await queue.sendPending(pairing: pairing)
        try check(queue.items().isEmpty && queue.refusedCount(pairing.destination) == 0, "The laptop didn't save both captures.")
        let found = try await Bridge.answer("search", "brass hinge", pairing: pairing)
        try check(found.contains("brass-hinge"), "Search answered: \(found)")

        // After the phone is removed, a new capture stays queued on the phone.
        try await Bridge.send("unpair", pairing: pairing, timeout: 10)
        let late = try queue.enqueue(Data("Order brass hinges".utf8), type: "text/plain", reason: "", destination: pairing.destination)
        do {
            try await queue.sendPending(pairing: pairing)
            throw PhoneError.message("The laptop accepted a removed phone.")
        } catch is PairingRemoved {}
        try check(queue.contains(late), "A removed phone lost its capture.")
        print("Refused another certificate, paired over pinned TLS, saved a PNG and a link, found the link and kept a capture after removal.")
    }
}
