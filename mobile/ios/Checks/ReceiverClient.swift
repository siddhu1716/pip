import Foundation

/// A fresh process for each phase. The Python driver supplies two temporary desktop profiles.
@main struct ReceiverClient {
    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        let root = URL(fileURLWithPath: args[1])
        let pairA = args[2], pairB = args[3], stage = args[4]
        let aFile = FocusFile(url: root.appendingPathComponent("A/state")), bFile = FocusFile(url: root.appendingPathComponent("B/state"))
        var a = try aFile.load(), b = try bFile.load()
        let aKey = Bridge.destination(pairA)!, bKey = Bridge.destination(pairB)!
        let queue = CaptureQueue(root: root.appendingPathComponent("A/captures"))
        func flush(_ file: FocusFile, _ pair: String) async throws {
            var record = try file.load()
            await deliverFocus(current: { record.pending }, destination: { Bridge.destination(pair) }, send: { update in
                _ = try await Bridge.send(update.active ? "focus:on" : "focus:off", data: Data(), pairing: pair, timeout: 5)
            }, acknowledge: { update in record.acknowledge(update); try file.write(record) })
            if record.pending != nil { throw URLError(.cannotConnectToHost) }
        }
        func isFocused(_ pair: String) async throws -> Bool {
            struct Overview: Decodable { let focus: Bool }
            let json = try await Bridge.send("overview", data: Data(), pairing: pair, timeout: 5)
            return try JSONDecoder().decode(Overview.self, from: Data(json.utf8)).focus
        }
        switch stage {
        case "offline":
            try a.tap("same", choice: Data("A".utf8), approved: true, destination: aKey)
            try aFile.write(a)
            precondition(b.session == nil)
            try b.tap("same", choice: Data("B".utf8), approved: true, destination: bKey)
            try bFile.write(b)
            try queue.enqueue(Data("https://example.org/brass-hinge".utf8), type: "text/plain", reason: "Fit the lamp", destination: aKey)
            let image = Data(base64Encoded: "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAECAIAAADJUWIXAAAAEklEQVR4nGNkaGBABkwoPMJ8ACBAAIjhWxzpAAAAAElFTkSuQmCC")!
            try queue.enqueue(image, type: "image/png", reason: "Measure the sleeve", destination: aKey)
            do { try await flush(aFile, pairA); throw PhoneError.message("An offline receiver acknowledged focus.") }
            catch URLError.cannotConnectToHost {}
            do { try await queue.sendPending(pairing: pairA); throw PhoneError.message("An offline receiver acknowledged a capture.") }
            catch is URLError {}
            precondition(try! aFile.load().session?.choice == Data("A".utf8))
            precondition(try! queue.items().count == 2)
        case "reconnect":
            try await flush(aFile, pairA); try await flush(bFile, pairB)
            try await queue.sendPending(pairing: pairB)
            precondition(try! queue.items().count == 2)
            do {
                try await queue.deliver(to: aKey) { item, data in
                    _ = try await Bridge.send("capture", data: data, type: item.type, note: item.reason, pairing: pairA)
                    throw URLError(.networkConnectionLost)
                }
            } catch URLError.networkConnectionLost {}
            try await queue.sendPending(pairing: pairA)
            precondition(try! queue.items().isEmpty)
        case "finish":
            let expired = try await isFocused(pairA), other = try await isFocused(pairB)
            precondition(!expired && other && a.session?.choice == Data("A".utf8))
            try a.tap("same", choice: nil, approved: true, destination: aKey); try aFile.write(a)
            try await flush(aFile, pairA)
        case "restart":
            try a.tap("same", choice: Data("A".utf8), approved: true, destination: aKey); try aFile.write(a)
            try await flush(aFile, pairA)
        case "recover":
            try a.recover(expected: a.session!.id, authenticated: true, destination: aKey)
            try aFile.write(a); try await flush(aFile, pairA)
            let foreign = try await Bridge.send("search", data: Data("sleeve".utf8), pairing: pairB)
            precondition(!foreign.contains("Measure the sleeve"))
            precondition(b.session?.choice == Data("B".utf8))
        default: fatalError("Unknown phase")
        }
    }
}
