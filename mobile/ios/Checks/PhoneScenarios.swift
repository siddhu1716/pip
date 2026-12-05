import Foundation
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
    let a = Bridge.destination("http://192.168.1.2:47632/capture/owner-A")!
    let b = Bridge.destination("http://192.168.1.3:47632/capture/owner-B")!
    try require(Bridge.destination("http://10.0.0.8:47632/capture/owner-A") == a && a != b, "Wrong pairing identity")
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

/// Answers Pip's capture uploads with a chosen HTTP status per content type, like a paired laptop.
private final class StubLaptop: URLProtocol {
    static var statuses = [String: Int]()
    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "192.168.1.9" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        let status = Self.statuses[request.value(forHTTPHeaderField: "Content-Type") ?? ""] ?? 201
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

@MainActor func checkRefusedCapture(at root: URL) async throws {
    URLProtocol.registerClass(StubLaptop.self)
    defer { URLProtocol.unregisterClass(StubLaptop.self); StubLaptop.statuses = [:] }
    let pairing = "http://192.168.1.9:47632/capture/owner-A"
    let a = Bridge.destination(pairing)!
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
    try queue.discardRefused(a)
    try require(queue.refusedCount(a) == 0 && !queue.refused(unreadable) && queue.contains(waiting), "Removing refused captures failed")
}
