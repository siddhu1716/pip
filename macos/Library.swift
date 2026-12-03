import Foundation
import SQLite3

struct LibraryError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

struct SavedItem {
    let id: Int64
    let text: String
}

struct ProjectFocus {
    let id: Int64
    let project: String
    let step: String
    let deadline: Date

    func relatedItem(in items: [SavedItem]) -> SavedItem? {
        let common: Set<String> = ["an", "and", "are", "as", "at", "be", "by", "do", "for", "from",
                                   "in", "is", "it", "my", "of", "on", "or", "our", "that", "the",
                                   "this", "to", "with"]
        func words(_ text: String) -> Set<String> {
            let folded = text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: .current)
            return Set(folded.components(separatedBy: CharacterSet.alphanumerics.inverted)
                .filter { $0.count > 1 }).subtracting(common)
        }
        let stepWords = words(step)
        let projectWords = words(project)
        var best: SavedItem?
        var bestScore = 0
        // Library order is newest first, so ties keep the most recent save.
        for item in items {
            let terms = words(item.text)
            let score = 2 * stepWords.intersection(terms).count + projectWords.intersection(terms).count
            if score > bestScore {
                best = item
                bestScore = score
            }
        }
        return best
    }
}

final class Library {
    private var db: OpaquePointer?
    private let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)

    static func defaultDirectory() throws -> URL {
        try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                    appropriateFor: nil, create: true)
            .appendingPathComponent("Pip/MacPreview", isDirectory: true)
    }

    init(directory: URL) throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let path = directory.appendingPathComponent("library.sqlite3").path
        guard sqlite3_open(path, &db) == SQLITE_OK else {
            let error = failure()
            sqlite3_close(db)
            db = nil
            throw error
        }
        sqlite3_busy_timeout(db, 3000)
        let schema = """
        CREATE TABLE IF NOT EXISTS saves(id INTEGER PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), project TEXT NOT NULL, step TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS focus_sessions(
            id INTEGER PRIMARY KEY, project TEXT NOT NULL, step TEXT NOT NULL,
            started REAL NOT NULL, deadline REAL NOT NULL, ended REAL);
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_focus ON focus_sessions((1)) WHERE ended IS NULL;
        """
        guard sqlite3_exec(db, schema, nil, nil, nil) == SQLITE_OK else { throw failure() }
    }

    deinit { sqlite3_close(db) }

    private func failure() -> LibraryError {
        LibraryError(message: db.map { String(cString: sqlite3_errmsg($0)) } ?? "Pip could not open its local library.")
    }

    private func statement<T>(_ sql: String, _ values: [String], _ body: (OpaquePointer) throws -> T) throws -> T {
        var raw: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &raw, nil) == SQLITE_OK, let stmt = raw else { throw failure() }
        defer { sqlite3_finalize(stmt) }
        for (offset, value) in values.enumerated() {
            guard sqlite3_bind_text(stmt, Int32(offset + 1), value, -1, transient) == SQLITE_OK else { throw failure() }
        }
        return try body(stmt)
    }

    private func execute(_ sql: String, _ values: [String]) throws {
        try statement(sql, values) { stmt in
            guard sqlite3_step(stmt) == SQLITE_DONE else { throw failure() }
        }
    }

    func save(_ text: String) throws {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { throw LibraryError(message: "Enter a note or a link first.") }
        try execute("INSERT INTO saves(body) VALUES(?)", [value])
    }

    func search(_ text: String) throws -> [SavedItem] {
        let term = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return try statement("SELECT id, body FROM saves WHERE instr(lower(body),lower(?))>0 ORDER BY id DESC", [term]) { stmt in
            var rows = [SavedItem]()
            var result = sqlite3_step(stmt)
            while result == SQLITE_ROW {
                rows.append(SavedItem(id: sqlite3_column_int64(stmt, 0), text: String(cString: sqlite3_column_text(stmt, 1))))
                result = sqlite3_step(stmt)
            }
            guard result == SQLITE_DONE else { throw failure() }
            return rows
        }
    }

    func remove(_ id: Int64) throws {
        try execute("DELETE FROM saves WHERE id=?", [String(id)])
    }

    func setCheckpoint(project: String, step: String) throws {
        let clean = [project, step].map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        guard clean.allSatisfy({ !$0.isEmpty }) else { throw LibraryError(message: "Enter the project and its next step.") }
        try execute("INSERT OR REPLACE INTO checkpoint(id,project,step) VALUES(1,?,?)", clean)
    }

    func checkpoint() throws -> (String, String)? {
        try statement("SELECT project,step FROM checkpoint WHERE id=1", []) { stmt in
            switch sqlite3_step(stmt) {
            case SQLITE_DONE: return nil
            case SQLITE_ROW: return (String(cString: sqlite3_column_text(stmt, 0)), String(cString: sqlite3_column_text(stmt, 1)))
            default: throw failure()
            }
        }
    }

    func activeFocus(now: Date = Date()) throws -> ProjectFocus? {
        try execute("UPDATE focus_sessions SET ended=deadline WHERE ended IS NULL AND deadline<=?",
                    [String(now.timeIntervalSince1970)])
        return try statement("SELECT id,project,step,deadline FROM focus_sessions WHERE ended IS NULL", []) { stmt in
            switch sqlite3_step(stmt) {
            case SQLITE_DONE: return nil
            case SQLITE_ROW:
                return ProjectFocus(id: sqlite3_column_int64(stmt, 0),
                                    project: String(cString: sqlite3_column_text(stmt, 1)),
                                    step: String(cString: sqlite3_column_text(stmt, 2)),
                                    deadline: Date(timeIntervalSince1970: sqlite3_column_double(stmt, 3)))
            default: throw failure()
            }
        }
    }

    func startFocus(minutes: Int, now: Date = Date()) throws -> ProjectFocus {
        guard [25, 50].contains(minutes) else { throw LibraryError(message: "Choose 25 or 50 minutes.") }
        try execute("BEGIN IMMEDIATE", [])
        do {
            let session: ProjectFocus
            if let running = try activeFocus(now: now) {
                session = running
            } else {
                let start = now.timeIntervalSince1970
                try execute("""
                    INSERT INTO focus_sessions(project,step,started,deadline)
                    SELECT project,step,?,? FROM checkpoint WHERE id=1
                    """, [String(start), String(start + Double(minutes * 60))])
                guard let started = try activeFocus(now: now) else {
                    throw LibraryError(message: "Save a project checkpoint before starting focus.")
                }
                session = started
            }
            try execute("COMMIT", [])
            return session
        } catch {
            try? execute("ROLLBACK", [])
            throw error
        }
    }

    func finishFocus(id: Int64, now: Date = Date()) throws {
        try execute("UPDATE focus_sessions SET ended=min(deadline,max(started,CAST(? AS REAL))) WHERE id=? AND ended IS NULL",
                    [String(now.timeIntervalSince1970), String(id)])
    }
}
