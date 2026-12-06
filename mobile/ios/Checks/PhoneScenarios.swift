import CryptoKit
import Foundation
import Security
#if canImport(UIKit)
@testable import Pip
#endif

private func require(_ result: @autoclosure () throws -> Bool, _ message: String) throws {
    if try !result() { throw NSError(domain: "Pip acceptance", code: 1, userInfo: [NSLocalizedDescriptionKey: message]) }
}

private func rejected(_ operation: () throws -> Void) throws {
    do { try operation() } catch is PhoneError { return }
    throw PhoneError.message("An invalid focus change was accepted.")
}

@MainActor func checkPhoneOwners(at root: URL) async throws {
    let aFile = FocusFile(url: root.appendingPathComponent("A/state.json"))
    let bFile = FocusFile(url: root.appendingPathComponent("B/state.json"))
    let aChoice = Data("A-selected-app".utf8), bChoice = Data("B-selected-category".utf8)
    var a = try aFile.load(), b = try bFile.load()
    try rejected { try a.tap("same-dock", choice: aChoice, approved: false, destination: "A") }
    try rejected { try a.tap("same-dock", choice: nil, approved: true, destination: "A") }
    try a.tap("same-dock", choice: aChoice, approved: true, destination: "A"); try aFile.write(a)
    try require(b.session == nil && b.pending == nil, "Starting A affected B")
    try b.tap("same-dock", choice: bChoice, approved: true, destination: "B"); try bFile.write(b)
    try rejected { try a.tap("wrong-dock", choice: nil, approved: true, destination: "A") }
    var calls = 0
    func syncA(_ destination: String, _ send: (FocusUpdate) async throws -> Void) async {
        await deliverFocus(current: { a.pending }, destination: { destination }, send: send, acknowledge: { update in
            a.acknowledge(update); try aFile.write(a)
        })
    }
    await syncA("A") { _ in calls += 1; throw URLError(.notConnectedToInternet) }
    try require(calls == 1 && a.pending?.active == true, "Offline update disappeared")
    a = try aFile.load(); b = try bFile.load()
    try require(a.session?.choice == aChoice && b.session?.choice == bChoice, "Selections crossed on relaunch")
    try require(a.shields(approved: false) == .needsPermission && b.shields(approved: true) == .apply(bChoice), "Permission loss crossed owners")
    try require(a.shields(approved: true) == .apply(aChoice), "Restoring permission lost the selected apps")
    await syncA("B") { _ in calls += 1 }
    try require(calls == 1 && a.pending != nil, "Sent A's update to B")
    await syncA("A") { _ in calls += 1 }
    try require(a.pending == nil && a.session?.choice == aChoice, "Reconnect released the phone")
    // The real desktop overview has an independent elapsed timer; reading it cannot change the local record.
    let overview = try JSONDecoder().decode([String: Bool].self, from: Data(#"{"focus":false}"#.utf8))
    try require(overview["focus"] == false && a.session != nil, "Desktop expiry released a phone")
    try a.tap("same-dock", choice: nil, approved: false, destination: "A"); try aFile.write(a)
    try require(a.session == nil && a.pending?.active == false && b.session?.choice == bChoice, "Dock finish isolation failed")
    await syncA("A") { update in
        if !update.active { try a.tap("same-dock", choice: aChoice, approved: true, destination: "A"); try aFile.write(a) }
    }
    try require(a.pending == nil && a.session != nil, "A late response discarded a newer update")
    try rejected { try a.recover(expected: a.session?.id, authenticated: false, destination: "A") }
    try rejected { try a.recover(expected: UUID(), authenticated: true, destination: "A") }
    try a.recover(expected: a.session?.id, authenticated: true, destination: "A"); try aFile.write(a)
    try require(a.shields(approved: true) == .clear, "Recovered phone kept its shield request")
    try require(a.session == nil && a.dock == nil && a.pending?.active == false, "Owner recovery failed")
    try require(try bFile.load().session?.choice == bChoice, "A's recovery changed B")
    await syncA("A") { _ in calls += 1 }
    try require(try aFile.load().pending == nil, "Recovery receipt did not survive restart")
}

@MainActor func checkCaptureRetry(at root: URL) async throws {
    let folder = root.appendingPathComponent("phone-A")
    let first = CaptureQueue(root: folder)
    let a = laptop(laptopA).destination
    let b = laptop(laptopB).destination
    // A new code, token and address for the same laptop certificate keep the same queue.
    try require(laptop(laptopA, token: "token-after-new-code", host: "10.0.0.8").destination == a && a != b, "Wrong pairing identity")
    try first.enqueue(Data("https://example.org/hinge".utf8), type: "text/plain", reason: "Fit the hinge", destination: a)
    try first.enqueue(Data([0xff, 0xd8, 0xff]), type: "image/jpeg", reason: "Measure the slot", destination: a)
    do { try await first.deliver(to: a) { _,_ in throw URLError(.networkConnectionLost) } } catch is URLError {}
    let reopened = CaptureQueue(root: folder)
    try await reopened.deliver(to: b) { _,_ in throw PhoneError.message("Wrong owner received a private capture") }
    try require(try reopened.items().count == 2, "Pending captures lost")
    var deliveries = [UUID: Data]()
    do {
        try await reopened.deliver(to: a) { item, data in
            deliveries[item.id] = data
            throw URLError(.timedOut) // The receiver committed before the connection closed.
        }
    } catch is URLError {}
    try await reopened.deliver(to: a) { item, data in
        try require(!item.reason.isEmpty, "Lost reason")
        if let previous = deliveries[item.id] { try require(previous == data, "Retry changed content") }
        deliveries[item.id] = data
    }
    try require(try reopened.items().isEmpty && deliveries.count == 2 && reopened.lastDelivery(a) != nil && reopened.lastDelivery(b) == nil, "Delivery receipt failed")
}

/// Answers Pip's HTTPS requests like Pip Desk. Captures get a chosen status per content type, and a removed token gets 401.
/// A sleeping laptop never answers.
private final class StubLaptop: URLProtocol {
    static var statuses = [String: Int]()
    static var revoked = Set<String>()
    static var seen = [(request: URLRequest, body: Data)]()
    static var asleep = false
    /// A URLProtocol only answers sessions configured with it. Bridge makes its own pinned sessions.
    static var configuration: URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubLaptop.self]
        return configuration
    }
    static func last(_ path: String) -> (request: URLRequest, body: Data)? {
        seen.last { $0.request.url?.path == path }
    }
    static func reset() {
        Bridge.configuration = .ephemeral
        statuses = [:]
        revoked = []
        seen = []
        asleep = false
    }

    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "192.168.1.9" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        if Self.asleep {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }
        var body = Data()
        if let stream = request.httpBodyStream {
            stream.open()
            let size = 4096
            var buffer = [UInt8](repeating: 0, count: size)
            var count = stream.read(&buffer, maxLength: size)
            while count > 0 {
                body.append(contentsOf: buffer[0..<count])
                count = stream.read(&buffer, maxLength: size)
            }
            stream.close()
        } else if let data = request.httpBody {
            body = data
        }
        Self.seen.append((request, body))
        let path = request.url?.path ?? ""
        let code = (try? JSONDecoder().decode([String: String].self, from: body))?["code"] ?? ""
        let authorization = request.value(forHTTPHeaderField: "Authorization") ?? ""
        var status = 404, reply = #"{"error":"This laptop doesn't offer that yet."}"#
        if path != "/v1/pair" && Self.revoked.contains(where: { authorization == "Bearer " + $0 }) {
            status = 401; reply = #"{"error":"Please pair this device."}"#
        } else if path == "/v1/pair" && code.hasPrefix("used") {
            status = 401; reply = #"{"error":"Code expired or already used."}"#
        } else if path == "/v1/pair" && code.hasPrefix("full") {
            status = 409; reply = #"{"error":"This laptop already has three paired phones. Remove one on the laptop, then pair again."}"#
        } else if path == "/v1/pair" {
            status = 201
            reply = #"{"id":"phone-\#(code)","token":"token-\#(code)","role":"phone","name":"Test iPhone","features":["capture","search"]}"#
        } else if path == "/v1/capture" {
            status = Self.statuses[request.value(forHTTPHeaderField: "Content-Type") ?? ""] ?? 201; reply = #"{"saved":true}"#
        } else if path == "/v1/search" {
            status = 200; reply = #"{"result":"example.org/brass-hinge"}"#
        } else if path == "/v1/ask" {
            status = 200; reply = #"{"result":"The 40 mm brass hinge."}"#
        } else if path == "/v1/focus" {
            status = 202; reply = #"{"id":"focus-1","requires_approval":false}"#
        }
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(reply.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

@MainActor func checkRefusedCapture(at root: URL) async throws {
    Bridge.configuration = StubLaptop.configuration
    defer { StubLaptop.reset() }
    let pairing = try await Bridge.pair(pairingLink("refused-0123456789"), store: MemoryPairingStore())
    let a = pairing.destination
    let queue = CaptureQueue(root: root.appendingPathComponent("refused"))
    StubLaptop.statuses = ["image/heic": 415]
    let link = try queue.enqueue(Data("https://example.org/hinge".utf8), type: "text/plain", reason: "", destination: a)
    let unreadable = try queue.enqueue(Data([0, 0, 0, 24]), type: "image/heic", reason: "Wrong format", destination: a)
    let photo = try queue.enqueue(Data([0xff, 0xd8, 0xff]), type: "image/jpeg", reason: "Measure the slot", destination: a)
    try await queue.sendPending(pairing: pairing)
    try require(try queue.items().isEmpty, "A capture the laptop refused blocked the captures queued with it")
    try require(queue.refused(unreadable) && !queue.refused(link) && !queue.refused(photo), "The wrong capture was set aside")
    try require(queue.refusedCount(a) == 1 && queue.lastDelivery(a) != nil, "The refused capture was not reported")
    // A busy or unreachable laptop is not a refusal: the capture stays queued for the next retry.
    StubLaptop.statuses = ["text/plain": 503]
    let waiting = try queue.enqueue(Data("Order brass hinges".utf8), type: "text/plain", reason: "", destination: a)
    do { try await queue.sendPending(pairing: pairing); throw PhoneError.message("A busy laptop acknowledged a capture.") }
    catch is URLError {}
    try require(queue.contains(waiting) && !queue.refused(waiting), "A busy laptop's capture was set aside")
    // A laptop that no longer recognises this phone isn't refusing the capture either. It waits until the phone pairs again.
    for status in [401, 403, 409] {
        StubLaptop.statuses = ["text/plain": status]
        do { try await queue.sendPending(pairing: pairing); throw PhoneError.message("A \(status) reply acknowledged a capture.") }
        catch is PairingRemoved {}
        try require(queue.contains(waiting) && !queue.refused(waiting), "A \(status) reply set the capture aside")
    }
    try queue.discardRefused(a)
    try require(queue.refusedCount(a) == 0 && !queue.refused(unreadable) && queue.contains(waiting), "Removing refused captures failed")
}

private let laptopA = String(repeating: "a1", count: 32)
private let laptopB = String(repeating: "b2", count: 32)

private func laptop(_ fingerprint: String, token: String = "token-A", host: String = "192.168.1.9") -> Pairing {
    Pairing(url: URL(string: "https://\(host):47634")!, fingerprint: fingerprint, id: "phone-" + token, token: token,
            name: "", features: ["capture", "search"])
}

/// A pairing link as Pip Desk writes it with Python's urlencode.
private func pairingLink(_ code: String, fingerprint: String = laptopA, host: String = "192.168.1.9") -> String {
    "pip://pair?u=https%3A%2F%2F\(host)%3A47634&c=\(code)&f=\(fingerprint)&n=Sid%27s+MacBook"
}

/// The message Pip shows for a pairing link it refuses.
private func refusal(_ link: String) throws -> String {
    do { _ = try PairingLink.read(link) } catch PhoneError.message(let text) { return text }
    throw PhoneError.message("Pip accepted the pairing link \(link)")
}

@MainActor func checkPairingLinks() throws {
    let code = "AbCdEfGh-_0123456789"
    let link = try PairingLink.read(" " + pairingLink(code, fingerprint: laptopA.uppercased()) + "\n")
    let expected = PairingLink(url: URL(string: "https://192.168.1.9:47634")!, code: code, fingerprint: laptopA, name: "Sid's MacBook")
    try require(link == expected, "A Pip Desk pairing link was misread")
    try require(try refusal("http://192.168.1.2:47632/capture/owner-A") == PairingLink.outdated, "An older save URL wasn't explained")
    try require(try refusal(pairingLink(code, host: "8.8.8.8")) != PairingLink.outdated, "A public address was misreported")
    _ = try refusal(pairingLink(code, fingerprint: String(laptopA.dropLast())))
    _ = try refusal(pairingLink(code, fingerprint: String(repeating: "g", count: 64)))
}

/// A self-signed P-256 certificate for 192.168.1.9 and the SHA-256 of its DER bytes, computed when it was made.
private let certificate = "MIIBNjCB3KADAgECAgEBMAoGCCqGSM49BAMCMBoxGDAWBgNVBAMMD1BpcCB0ZXN0IGxhcHRvcDAeFw0yNjAxMDEwMDAwMDBaFw00NjAxMDEwMDAwMDBaMBoxGDAWBgNVBAMMD1BpcCB0ZXN0IGxhcHRvcDBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABNpGYiqjBT7WD0L8maz10dzzntLK4vAgughunwWSIHQSse/CzFGgjw4JV4iwbPkuquImDyc2PL/DUC/KapblaN+jEzARMA8GA1UdEQQIMAaHBMCoAQkwCgYIKoZIzj0EAwIDSQAwRgIhALuQvMnq4fxMPAWXUd40IDzRh7D9pfXWl0D5U55qBfdxAiEA/qilkPrd4BVPtBsKWrSg5se0QuZ5uTIqn/6E7O/4hjs="
private let certificateSHA256 = "b969840d1d35681a538d4719dc9b7470d3616d29855046683ae5258c1192d231"

@MainActor func checkPinnedCertificate() throws {
    guard let der = Data(base64Encoded: certificate), let leaf = SecCertificateCreateWithData(nil, der as CFData) else {
        throw PhoneError.message("The test certificate didn't load.")
    }
    let digest = SHA256.hash(data: der).map { String(format: "%02x", $0) }.joined()
    try require(digest == certificateSHA256, "The test certificate changed")
    try require(Bridge.fingerprint(of: leaf) == digest, "Pip's certificate fingerprint differs from Pip Desk's")
    var made: SecTrust?
    guard SecTrustCreateWithCertificates(leaf, SecPolicyCreateBasicX509(), &made) == errSecSuccess, let trust = made else {
        throw PhoneError.message("The test trust didn't build.")
    }
    try require(Bridge.trusts(trust, fingerprint: digest.uppercased()), "The paired laptop's certificate was refused")
    try require(!Bridge.trusts(trust, fingerprint: laptopA), "A different certificate was trusted")
}

/// Pairing, the requests Pip Desk expects, removal and a second laptop, against a stand-in laptop.
@MainActor func checkPairing(at root: URL) async throws {
    Bridge.configuration = StubLaptop.configuration
    defer { StubLaptop.reset() }
    let store = MemoryPairingStore()
    for (code, message) in [("used-0123456789abcdef", "This code expired or was already used. Show a new code on your laptop."),
                            ("full-0123456789abcdef", "This laptop already has three paired phones. Remove one on the laptop, then pair again.")] {
        do { _ = try await Bridge.pair(pairingLink(code), store: store); throw PhoneError.message("A refused code paired.") }
        catch PhoneError.message(let text) where text == message {}
    }
    try require(store.pairing == nil, "A refused code was kept")

    let first = try await Bridge.pair(pairingLink("first-0123456789abcd"), store: store)
    let pair = StubLaptop.last("/v1/pair")
    let sentCode = (try? JSONDecoder().decode([String: String].self, from: pair?.body ?? Data()))?["code"]
    try require(sentCode == "first-0123456789abcd", "Pairing didn't send its one-time code")
    try require(pair?.request.value(forHTTPHeaderField: "Content-Type") == "application/json", "Pairing didn't send JSON")
    try require(store.pairing == first && first.features == ["capture", "search"], "Pairing didn't keep the laptop's features")
    try require(first.id == "phone-first-0123456789abcd" && first.token == "token-first-0123456789abcd", "Pairing didn't keep the device")
    try require(first.name == "Sid's MacBook" && !first.offers("focus"), "Pairing misread the laptop")

    let queue = CaptureQueue(root: root.appendingPathComponent("paired"))
    let png = Data([0x89, 0x50, 0x4e, 0x47])
    let photo = try queue.enqueue(png, type: "image/png", reason: "for my desk", destination: first.destination)
    try await queue.sendPending(pairing: first)
    let capture = StubLaptop.last("/v1/capture")
    try require(!queue.contains(photo) && capture?.body == png, "The capture didn't reach /v1/capture")
    try require(capture?.request.value(forHTTPHeaderField: "Authorization") == "Bearer token-first-0123456789abcd", "The capture lacked the token")
    try require(capture?.request.value(forHTTPHeaderField: "X-Pip-Device") == "phone-first-0123456789abcd", "The capture lacked the device")
    let note64 = Data("for my desk".utf8).base64EncodedString()
    try require(capture?.request.value(forHTTPHeaderField: "X-Pip-Note") == note64, "The capture lost its note")
    try require(capture?.request.value(forHTTPHeaderField: "Content-Type") == "image/png", "The capture lost its type")
    let found = try await Bridge.answer("search", "brass hinge", pairing: first)
    let query = (try? JSONDecoder().decode([String: String].self, from: StubLaptop.last("/v1/search")?.body ?? Data()))?["query"]
    try require(found == "example.org/brass-hinge" && query == "brass hinge", "Search didn't follow the laptop's contract")

    // A focus request carries the update's ID, so the full Pip desktop can ignore a resend.
    let update = FocusUpdate(id: UUID(), destination: first.destination, active: true)
    try await Bridge.focus(update, pairing: first)
    let focus = (try? JSONSerialization.jsonObject(with: StubLaptop.last("/v1/focus")?.body ?? Data())) as? [String: Any]
    try require(focus?["request_id"] as? String == update.id.uuidString, "Focus didn't send its request ID")
    try require(focus?["active"] as? Bool == true, "Focus didn't send its state")

    // Removed on the laptop: the capture waits until this phone pairs with the same laptop again.
    StubLaptop.revoked = [first.token]
    let note = try queue.enqueue(Data("Order brass hinges".utf8), type: "text/plain", reason: "", destination: first.destination)
    do { try await queue.sendPending(pairing: first); throw PhoneError.message("A removed phone's capture was acknowledged.") }
    catch is PairingRemoved {}
    try require(queue.contains(note) && !queue.refused(note), "A removed phone lost its capture")
    let again = try await Bridge.pair(pairingLink("again-0123456789abcd"), store: store)
    try require(again.destination == first.destination && store.pairing == again, "Pairing the same laptop again moved its captures")
    try await queue.sendPending(pairing: again)
    let bearer = "Bearer " + again.token
    try require(!queue.contains(note) && StubLaptop.last("/v1/capture")?.request.value(forHTTPHeaderField: "Authorization") == bearer,
                "The capture didn't use the new pairing")

    // Another laptop has its own queue.
    let other = try await Bridge.pair(pairingLink("other-0123456789abcd", fingerprint: laptopB), store: MemoryPairingStore())
    try require(other.destination != first.destination, "Two laptops share a queue")
    let mine = try queue.enqueue(Data("Measure the sleeve".utf8), type: "text/plain", reason: "", destination: first.destination)
    StubLaptop.seen = []
    try await queue.sendPending(pairing: other)
    try require(StubLaptop.seen.isEmpty && queue.contains(mine), "A capture went to another laptop")
}

/// Send asks the laptop only when the words end in a question mark and nothing is attached. Everything else is saved.
@MainActor func checkChatRules() throws {
    try require(ChatRule.isQuestion("Where is the brass hinge link?", attached: false), "A question was saved instead of asked")
    try require(ChatRule.isQuestion("  where did I save the hinge? \n", attached: false), "Spaces after a question saved it")
    try require(!ChatRule.isQuestion("Which hinge fits?", attached: true), "A photo whose note ends in a question wasn't saved")
    try require(!ChatRule.isQuestion("Order brass hinges", attached: false), "A note asked the laptop")
    try require(!ChatRule.isQuestion("Is ? the hinge", attached: false), "A question mark inside a note asked the laptop")
    try require(!ChatRule.canSend(" \n ", attached: false) && ChatRule.canSend("", attached: true) && ChatRule.canSend("hinge", attached: false),
                "Send was enabled with nothing to send")
    try require(ChatRule.linkHost("Fit the lamp https://example.org/brass-hinge") == "example.org", "A link's host wasn't shown")
    try require(ChatRule.linkHost("Order brass hinges") == nil, "A note showed a link")
    // One status line under Pip's name, in the Android app's words.
    let mac = "Sid's MacBook"
    let lines = [ChatRule.status(laptop: nil, sending: true, waiting: 2, stalled: true, contacted: true),
                 ChatRule.status(laptop: mac, sending: true, waiting: 2, stalled: true, contacted: false),
                 ChatRule.status(laptop: mac, sending: false, waiting: 2, stalled: true, contacted: true),
                 ChatRule.status(laptop: mac, sending: false, waiting: 0, stalled: true, contacted: true),
                 ChatRule.status(laptop: mac, sending: false, waiting: 1, stalled: false, contacted: false)]
    try require(lines == ["Not paired · Tap to pair", "Sending to Sid's MacBook…", "2 waiting · sends when Sid's MacBook is awake",
                          "Connected to Sid's MacBook", "Paired with Sid's MacBook"], "The status line read \(lines)")
    try require(ChatRule.delivered(1, to: mac) == "Delivered 1 save to Sid's MacBook."
                && ChatRule.delivered(3, to: mac) == "Delivered 3 saves to Sid's MacBook.", "The delivery line was misworded")
}

/// The chat survives a relaunch and lines from Save to Pip, and keeps only its newest 200 lines.
@MainActor func checkChatHistory(at root: URL) throws {
    let folder = root.appendingPathComponent("chat-history")
    let history = ChatHistory(root: folder)
    try require(history.entries().isEmpty, "A new chat wasn't empty")
    let photo = try history.append(ChatEntry(sender: .me, text: "Measure the slot", media: .image, size: 3), thumbnail: Data([0xff, 0xd8, 0xff]))
    let thumbnail = history.thumbnail(photo)?.path ?? ""
    try require(FileManager.default.fileExists(atPath: thumbnail), "The photo's thumbnail wasn't kept")
    for line in 1...204 { try history.append(ChatEntry(sender: line.isMultiple(of: 2) ? .pip : .me, text: "Line \(line)")) }
    let kept = ChatHistory(root: folder).entries()
    try require(kept.count == ChatHistory.limit && kept.first?.text == "Line 5" && kept.last?.text == "Line 204",
                "The chat didn't keep its newest 200 lines in order")
    try require(!FileManager.default.fileExists(atPath: thumbnail), "A dropped line's thumbnail stayed on the phone")
}

/// Captures wait on the phone while the laptop sleeps and go oldest first when it wakes. Questions are never queued.
@MainActor func checkChatDelivery(at root: URL) async throws {
    Bridge.configuration = StubLaptop.configuration
    defer { StubLaptop.reset() }
    let pairing = try await Bridge.pair(pairingLink("chat-0123456789abcdef"), store: MemoryPairingStore())
    let queue = CaptureQueue(root: root.appendingPathComponent("chat-queue"))
    let history = ChatHistory(root: root.appendingPathComponent("chat-lines"))
    let laptop = pairing.destination

    StubLaptop.asleep = true
    let link = Data("https://example.org/brass-hinge".utf8), photo = Data([0xff, 0xd8, 0xff])
    let linkID = try queue.enqueue(link, type: "text/plain", reason: "", destination: laptop)
    try history.append(ChatEntry(sender: .me, text: "https://example.org/brass-hinge", link: "example.org", capture: linkID, delivery: .waiting))
    let photoID = try queue.enqueue(photo, type: "image/jpeg", reason: "Measure the slot", destination: laptop)
    try history.append(ChatEntry(sender: .me, text: "Measure the slot", media: .image, size: 3, capture: photoID, delivery: .waiting))
    do { try await history.deliver(queue, pairing: pairing); throw PhoneError.message("A sleeping laptop took a capture.") }
    catch is URLError {}
    let waiting = try queue.items().count
    try require(waiting == 2 && history.stalled(laptop), "A sleeping laptop's captures didn't wait on the phone")
    try require(history.entries().allSatisfy { $0.delivery == .waiting }, "A waiting capture showed as sent")
    let status = ChatRule.status(laptop: pairing.displayName, sending: false, waiting: waiting, stalled: history.stalled(laptop), contacted: false)
    try require(status == "2 waiting · sends when Sid's MacBook is awake", "The status line read \(status)")
    let asleep = await ChatRule.answer("Where is the brass hinge?", pairing: pairing)
    try require(asleep.reply == ChatRule.asleep && !asleep.reached, "A sleeping laptop's answer read \(asleep.reply)")
    try require(try queue.items().count == 2, "A question was queued")

    // The laptop wakes. The waiting captures go oldest first, and Pip says so once.
    StubLaptop.asleep = false
    try await history.deliver(queue, pairing: pairing)
    let sent = StubLaptop.seen.filter { $0.request.url?.path == "/v1/capture" }.map { $0.body }
    try require(try queue.items().isEmpty && !history.stalled(laptop) && sent == [link, photo], "The waiting captures didn't go oldest first")
    var lines = history.entries()
    try require(lines.filter { $0.capture != nil }.allSatisfy { $0.delivery == .delivered }, "A delivered capture still showed as waiting")
    try require(lines.last?.sender == .pip && lines.last?.text == "Delivered 2 saves to Sid's MacBook.", "Pip didn't say the waiting saves arrived")
    try await history.deliver(queue, pairing: pairing)
    try require(history.entries() == lines, "Pip announced the same delivery twice")

    // Sent at once with no failed attempt before it: delivered, without an announcement.
    let noteID = try queue.enqueue(Data("Order brass hinges".utf8), type: "text/plain", reason: "", destination: laptop)
    try history.append(ChatEntry(sender: .me, text: "Order brass hinges", capture: noteID, delivery: .waiting))
    try await history.deliver(queue, pairing: pairing)
    lines = history.entries()
    try require(lines.last?.capture == noteID && lines.last?.delivery == .delivered, "A capture sent at once wasn't shown as delivered")

    // The laptop refuses a format. Its line says so, and removing the capture removes the line.
    StubLaptop.statuses = ["image/heic": 415]
    let heicID = try queue.enqueue(Data([0, 0, 0, 24]), type: "image/heic", reason: "", destination: laptop)
    try history.append(ChatEntry(sender: .me, text: "", media: .image, size: 4, capture: heicID, delivery: .waiting))
    try await history.deliver(queue, pairing: pairing)
    try require(history.entries().last?.delivery == .refused && !history.stalled(laptop), "A refused capture didn't say so")
    try queue.discard(heicID)
    try history.reconcile(queue)
    try require(!queue.refused(heicID) && history.entries() == lines, "Removing a refused capture left it on the phone or in the chat")

    // Questions search Pip Desk, and ask a laptop that answers in words.
    let found = await ChatRule.answer("Where is the brass hinge?", pairing: pairing)
    let query = (try? JSONDecoder().decode([String: String].self, from: StubLaptop.last("/v1/search")?.body ?? Data()))?["query"]
    try require(found.reply == "example.org/brass-hinge" && found.reached && query == "Where is the brass hinge?", "Pip Desk wasn't searched")
    let full = Pairing(url: pairing.url, fingerprint: pairing.fingerprint, id: pairing.id, token: pairing.token, name: pairing.name,
                       features: pairing.features + ["ask"])
    let answered = await ChatRule.answer("Which hinge fits?", pairing: full)
    try require(answered.reply == "The 40 mm brass hinge." && StubLaptop.last("/v1/ask") != nil, "A laptop that answers questions wasn't asked")
    try require(try queue.items().isEmpty, "A question was queued")
}
