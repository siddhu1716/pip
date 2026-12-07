import CryptoKit
import Foundation
import Security

enum Bridge {
    /// The app group Pip and Save to Pip share. A sideloading tool re-signs Pip with a group unique to the tester's Apple ID
    /// but leaves Info.plist as built, so the bundle's provisioning profile names the group when Info.plist's has no container.
    static let group = Bridge.appGroup(
        named: Bundle.main.object(forInfoDictionaryKey: "PipAppGroup") as? String ?? "group.app.pip.personal",
        profile: Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision").flatMap { try? Data(contentsOf: $0) },
        hasContainer: { FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: $0) != nil })
    /// The folder Pip and Save to Pip share, if this build has its app group.
    static var container: URL? { FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) }
    static var defaults: UserDefaults { UserDefaults(suiteName: group)! }

    /// The named group, unless a provisioning profile is present and the named group has no container.
    /// Then the profile's first group that has one.
    static func appGroup(named: String, profile: Data?, hasContainer: (String) -> Bool) -> String {
        guard let profile, !hasContainer(named) else { return named }
        return appGroups(inProfile: profile).first(where: hasContainer) ?? named
    }

    /// The app groups an embedded.mobileprovision grants. Its property list sits inside a signed CMS envelope.
    static func appGroups(inProfile data: Data) -> [String] {
        guard let start = data.range(of: Data("<?xml".utf8)),
              let end = data.range(of: Data("</plist>".utf8), in: start.lowerBound..<data.endIndex),
              let plist = try? PropertyListSerialization.propertyList(from: data[start.lowerBound..<end.upperBound], format: nil),
              let entitlements = (plist as? [String: Any])?["Entitlements"] as? [String: Any] else { return [] }
        return entitlements["com.apple.security.application-groups"] as? [String] ?? []
    }
    /// The background refresh that sends waiting captures. The app runs it, and Save to Pip can schedule it.
    static var deliveryTask: String { Bundle.main.object(forInfoDictionaryKey: "PipDeliveryTask") as? String ?? "app.pip.personal.delivery" }
    static let store: any PairingStore = KeychainPairingStore()
    /// The laptop this iPhone sends to, if it is paired.
    static var pairing: Pairing? { try? store.load() }
    /// Checks answer requests in place of a laptop by adding a URLProtocol to this configuration.
    static var configuration = URLSessionConfiguration.ephemeral

    /// Exchanges the link's one-time code for this phone's credential and keeps the pairing in `store`.
    static func pair(_ text: String, store: any PairingStore = Bridge.store, timeout: TimeInterval = 20) async throws -> Pairing {
        let link = try PairingLink.read(text)
        let body = try JSONSerialization.data(withJSONObject: ["code": link.code])
        let (reply, status) = try await post("pair", to: link.url, fingerprint: link.fingerprint, body: body, timeout: timeout)
        switch status {
        case 201: break
        case 401: throw PhoneError.message("This code expired or was already used. Show a new code on your laptop.")
        case 409: throw PhoneError.message((try? JSONDecoder().decode([String: String].self, from: reply))?["error"]
                                           ?? "This laptop already has three paired phones. Remove one on the laptop, then pair again.")
        default: throw PhoneError.message("Your laptop couldn’t use this code. Show a new code on your laptop.")
        }
        struct Device: Decodable { let id, token: String; let features: [String] }
        let device = try JSONDecoder().decode(Device.self, from: reply)
        let pairing = Pairing(url: link.url, fingerprint: link.fingerprint, id: device.id, token: device.token,
                              name: link.name, features: device.features)
        try store.save(pairing)
        // Older builds kept a plain-HTTP save URL with its secret here.
        defaults.removeObject(forKey: "pair")
        return pairing
    }

    /// A JSON request from this paired phone. Returns the laptop's reply.
    @discardableResult
    static func send(_ route: String, _ fields: [String: Any] = [:], pairing: Pairing, timeout: TimeInterval = 145) async throws -> Data {
        let body = try JSONSerialization.data(withJSONObject: fields)
        let (reply, status) = try await post(route, to: pairing.url, fingerprint: pairing.fingerprint, body: body,
                                             headers: credentials(pairing), timeout: timeout)
        try check(status)
        return reply
    }

    /// Pip Desk answers "search". The full Pip desktop also answers "ask".
    static func answer(_ route: String, _ query: String, pairing: Pairing, timeout: TimeInterval = 145) async throws -> String {
        struct Answer: Decodable { let result: String }
        let reply = try await send(route, ["query": query], pairing: pairing, timeout: timeout)
        return try JSONDecoder().decode(Answer.self, from: reply).result
    }

    /// The update's ID lets the laptop recognise a resend.
    static func focus(_ update: FocusUpdate, pairing: Pairing, timeout: TimeInterval = 5) async throws {
        try await send("focus", ["request_id": update.id.uuidString, "active": update.active], pairing: pairing, timeout: timeout)
    }

    /// Sends one original as it was captured. The note travels base64-encoded in a header.
    static func capture(_ data: Data, type: String, note: String, pairing: Pairing, timeout: TimeInterval = 145) async throws {
        var headers = credentials(pairing)
        if !note.isEmpty { headers["X-Pip-Note"] = Data(note.utf8).base64EncodedString() }
        let (_, status) = try await post("capture", to: pairing.url, fingerprint: pairing.fingerprint, body: data, type: type,
                                         headers: headers, timeout: timeout)
        if [400, 411, 413, 415].contains(status) { throw CaptureRefused(status: status) }
        // The laptop no longer recognises this phone's pairing. The capture waits until the phone pairs again.
        if [403, 409].contains(status) { throw PairingRemoved() }
        try check(status)
    }

    /// Lowercase hex SHA-256 of a certificate's DER bytes, as Pip Desk writes it in the pairing link.
    static func fingerprint(of certificate: SecCertificate) -> String {
        SHA256.hash(data: SecCertificateCopyData(certificate) as Data).map { String(format: "%02x", $0) }.joined()
    }

    /// The laptop's certificate is self-signed for an address, so only the one named in the pairing link is trusted.
    static func trusts(_ trust: SecTrust, fingerprint: String) -> Bool {
        guard let leaf = (SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first else { return false }
        return Bridge.fingerprint(of: leaf) == fingerprint.lowercased()
    }

    private static func credentials(_ pairing: Pairing) -> [String: String] {
        ["Authorization": "Bearer " + pairing.token, "X-Pip-Device": pairing.id]
    }

    private static func check(_ status: Int) throws {
        switch status {
        case 200..<300: return
        case 401: throw PairingRemoved()
        case 404: throw PhoneError.message("Your laptop doesn’t offer this yet.")
        default: throw URLError(.badServerResponse)
        }
    }

    private static func post(_ route: String, to laptop: URL, fingerprint: String, body: Data, type: String = "application/json",
                             headers: [String: String] = [:], timeout: TimeInterval) async throws -> (Data, Int) {
        var request = URLRequest(url: laptop.appendingPathComponent("v1/" + route), timeoutInterval: timeout)
        request.httpMethod = "POST"
        request.httpBody = body
        request.setValue(type, forHTTPHeaderField: "Content-Type")
        for (name, value) in headers { request.setValue(value, forHTTPHeaderField: name) }
        let session = URLSession(configuration: configuration, delegate: LocalOnly(fingerprint: fingerprint), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        let (reply, response) = try await session.data(for: request)
        return (reply, (response as? HTTPURLResponse)?.statusCode ?? 0)
    }
}
/// The laptop answered that it cannot accept this capture, so sending it again would fail the same way.
struct CaptureRefused: Error { let status: Int }
/// The laptop no longer accepts this phone's credential. Captures stay queued until the phone pairs again.
struct PairingRemoved: LocalizedError {
    var errorDescription: String? { "Your laptop removed this phone. Pair again in Settings." }
}
/// Trusts only the certificate named in the pairing link and never follows a redirect away from the paired laptop.
private final class LocalOnly: NSObject, URLSessionTaskDelegate {
    private let fingerprint: String
    init(fingerprint: String) { self.fingerprint = fingerprint }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           let trust = challenge.protectionSpace.serverTrust, Bridge.trusts(trust, fingerprint: fingerprint) {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}
