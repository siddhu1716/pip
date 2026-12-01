import Foundation

enum Bridge {
    static var defaults: UserDefaults {
        UserDefaults(suiteName: Bundle.main.object(forInfoDictionaryKey: "PipAppGroup") as? String ?? "group.app.pip.personal")!
    }
    static func endpoint(_ pairing: String, _ action: String) throws -> URL {
        guard var parts = URLComponents(string: pairing.trimmingCharacters(in: .whitespacesAndNewlines)),
              parts.scheme == "http", parts.user == nil, parts.password == nil,
              let host = parts.host, host.range(of: #"^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)[0-9.]+$"#, options: .regularExpression) != nil,
              parts.path.range(of: #"^/capture/[a-zA-Z0-9_-]+$"#, options: .regularExpression) != nil else {
            throw NSError(domain: "Pip", code: 1, userInfo: [NSLocalizedDescriptionKey:"Paste the private save URL from the laptop’s Phone tab."])
        }
        let key = parts.path.split(separator: "/")[1]
        let segments = action.split(separator: ":")
        parts.path = "/\(segments[0])/\(key)" + (segments.count == 2 ? "/\(segments[1])" : "")
        parts.query = nil; parts.fragment = nil
        guard let url = parts.url else { throw URLError(.badURL) }
        return url
    }
    static func send(_ action: String, data: Data, type: String = "text/plain", note: String = "", pairing: String? = nil) async throws -> String {
        let url = try endpoint(pairing ?? defaults.string(forKey: "pair") ?? "", action)
        var req = URLRequest(url: url, timeoutInterval: 145)
        req.httpMethod = "POST"; req.setValue(type, forHTTPHeaderField: "Content-Type")
        if !note.isEmpty { req.setValue(Data(note.utf8).base64EncodedString(), forHTTPHeaderField:"X-Pip-Note") }
        let (output, response) = try await URLSession.shared.upload(for: req, from: data, delegate: LocalOnly())
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else { throw URLError(.badServerResponse) }
        return String(decoding: output, as: UTF8.self)
    }
}
private final class LocalOnly: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}
