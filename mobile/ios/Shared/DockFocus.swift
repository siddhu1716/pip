import Foundation

enum PhoneError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self { case .message(let text): return text }
    }
}

enum ShieldDecision: Equatable {
    case clear, needsPermission, apply(Data)
}

struct DockSession: Codable, Equatable {
    let id: UUID
    let dock: String?
    let choice: Data
    let start: Date
}

struct FocusUpdate: Codable, Equatable {
    let id: UUID
    let destination: String
    let active: Bool
}

/// Only the phone's tap and authenticated recovery paths change the session.
/// The receiver acknowledges a desired desktop state. It never supplies a phone state.
struct DockFocus: Codable {
    var session: DockSession?
    var pending: FocusUpdate?
    var dock: String?

    func shields(approved: Bool) -> ShieldDecision {
        guard let session else { return .clear }
        return approved ? .apply(session.choice) : .needsPermission
    }

    mutating func tap(_ tag: String, choice: Data?, approved: Bool, destination: String?) throws {
        guard !tag.isEmpty else { throw PhoneError.message("Scan one Pip dock.") }
        if let session {
            guard session.dock == tag else { throw PhoneError.message("This is a different dock. Scan the dock that started focus.") }
            self.session = nil
        } else {
            guard approved else { throw PhoneError.message("Allow Screen Time access on this iPhone first.") }
            guard let choice else { throw PhoneError.message("Choose at least one app, category or website first.") }
            guard dock == nil || dock == tag else { throw PhoneError.message("Scan your paired dock or choose Replace dock.") }
            dock = tag
            session = DockSession(id: UUID(), dock: tag, choice: choice, start: Date())
        }
        queue(destination)
    }

    mutating func recover(expected: UUID?, authenticated: Bool, destination: String?) throws {
        guard authenticated, session?.id == expected else { throw PhoneError.message("Recovery cancelled. Your dock settings were kept.") }
        let wasActive = session != nil
        session = nil
        dock = nil
        if wasActive { queue(destination) }
    }

    mutating func queue(_ destination: String?) {
        pending = destination.map { FocusUpdate(id: UUID(), destination: $0, active: session != nil) }
    }

    mutating func acknowledge(_ update: FocusUpdate) {
        if pending == update { pending = nil }
    }
}

struct FocusFile {
    let url: URL
    func load() throws -> DockFocus {
        do { return try JSONDecoder().decode(DockFocus.self, from: Data(contentsOf: url)) }
        catch let error as CocoaError where error.code == .fileReadNoSuchFile { return DockFocus() }
    }
    func write(_ record: DockFocus) throws {
        var directory = url.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        var flags = URLResourceValues()
        flags.isExcludedFromBackup = true
        try directory.setResourceValues(flags)
        try JSONEncoder().encode(record).write(to: url, options: .atomic)
    }
}


// Serialize calls from the app. Recheck the current revision after every network await.
@MainActor func deliverFocus(current: () -> FocusUpdate?, destination: () -> String?,
                            send: (FocusUpdate) async throws -> Void,
                            acknowledge: (FocusUpdate) throws -> Void) async {
    while let update = current(), update.destination == destination() {
        do {
            try await send(update)
            try acknowledge(update)
        } catch {
            if update != current() { continue }
            return
        }
    }
}
