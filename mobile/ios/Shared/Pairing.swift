import CryptoKit
import Foundation
import Security

/// What Pip Desk's pairing QR code carries: the laptop's private HTTPS address, a one-time code and its certificate.
struct PairingLink: Equatable {
    let url: URL
    let code: String
    let fingerprint: String
    let name: String

    static let outdated = "This pairing link is from an older Pip. On your laptop, open Pip Desk, choose Phone inbox, then Pair a phone, and scan the new code."
    private static let invalid = "Scan the pairing code that Pip Desk shows on your laptop, or paste its whole link."
    private static let privateIPv4 = #"^(10\.[0-9]{1,3}|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]{1,3}\.[0-9]{1,3}$"#

    static func read(_ text: String) throws -> PairingLink {
        guard let link = URLComponents(string: text.trimmingCharacters(in: .whitespacesAndNewlines)) else {
            throw PhoneError.message(invalid)
        }
        if link.scheme?.lowercased() == "http" { throw PhoneError.message(outdated) }
        var values = [String: String]()
        for item in link.percentEncodedQueryItems ?? [] {
            // Pip Desk builds the link with Python's urlencode, which writes spaces as "+".
            values[item.name] = item.value?.replacingOccurrences(of: "+", with: " ").removingPercentEncoding
        }
        guard link.scheme?.lowercased() == "pip", link.host?.lowercased() == "pair",
              let address = values["u"].flatMap({ URLComponents(string: $0) }), address.scheme?.lowercased() == "https",
              address.user == nil, address.password == nil, ["", "/"].contains(address.path),
              let host = address.host, host.range(of: privateIPv4, options: .regularExpression) != nil,
              let port = address.port, let url = URL(string: "https://\(host):\(port)"),
              let code = values["c"], code.range(of: "^[A-Za-z0-9_-]{16,64}$", options: .regularExpression) != nil,
              let fingerprint = values["f"]?.lowercased(), fingerprint.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil
        else { throw PhoneError.message(invalid) }
        return PairingLink(url: url, code: code, fingerprint: fingerprint, name: values["n"] ?? "")
    }
}

/// A paired laptop and this phone's credential for it.
struct Pairing: Codable, Equatable {
    let url: URL
    let fingerprint: String
    let id: String
    let token: String
    let name: String
    let features: [String]

    /// Captures and focus updates belong to one laptop. Its certificate identifies it across new codes, tokens and addresses.
    var destination: String { SHA256.hash(data: Data(fingerprint.utf8)).map { String(format: "%02x", $0) }.joined() }

    func offers(_ feature: String) -> Bool { features.contains(feature) }
}

protocol PairingStore {
    func load() throws -> Pairing?
    func save(_ pairing: Pairing) throws
    func remove() throws
}

/// Shared with Save to Pip through the app group. Readable after the first unlock and never moved to another device.
struct KeychainPairingStore: PairingStore {
    private var item: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.pip.personal.pairing",
         kSecAttrAccount as String: "laptop", kSecAttrAccessGroup as String: Bridge.group]
    }

    func load() throws -> Pairing? {
        var query = item
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw failure(status) }
        return try JSONDecoder().decode(Pairing.self, from: data)
    }

    func save(_ pairing: Pairing) throws {
        let data = try JSONEncoder().encode(pairing)
        let values: [String: Any] = [kSecValueData as String: data,
                                     kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        var status = SecItemUpdate(item as CFDictionary, values as CFDictionary)
        if status == errSecItemNotFound {
            let added = item.merging(values) { _, new in new }
            status = SecItemAdd(added as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw failure(status) }
    }

    func remove() throws {
        let status = SecItemDelete(item as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw failure(status) }
    }

    private func failure(_ status: OSStatus) -> Error {
        PhoneError.message("Pip couldn’t reach its pairing in this iPhone’s Keychain (\(status)). Unlock your iPhone and try again.")
    }
}

/// For checks and the Mac test client. CI's unsigned simulator can't use Keychain access groups.
final class MemoryPairingStore: PairingStore {
    private(set) var pairing: Pairing?
    func load() -> Pairing? { pairing }
    func save(_ pairing: Pairing) { self.pairing = pairing }
    func remove() { pairing = nil }
}
