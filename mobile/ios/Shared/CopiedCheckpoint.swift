import Foundation

struct CopiedCheckpoint: Equatable {
    let project: String
    let step: String

    // The first two lines identify the format. The next step may span multiple lines.
    var text: String {
        let title = project.components(separatedBy: .newlines).joined(separator: " ")
        return "Pip checkpoint\nProject: " + title + "\nNext step: " + step
    }

    static func read(_ text: String) -> Self? {
        let lines = text.replacingOccurrences(of: "\r\n", with: "\n")
            .split(separator: "\n", maxSplits: 2, omittingEmptySubsequences: false)
        guard lines.count == 3, lines[0] == "Pip checkpoint",
              lines[1].hasPrefix("Project: "), lines[2].hasPrefix("Next step: ") else { return nil }
        let project = lines[1].dropFirst("Project: ".count).trimmingCharacters(in: .whitespacesAndNewlines)
        let step = lines[2].dropFirst("Next step: ".count).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !project.isEmpty, !step.isEmpty else { return nil }
        return Self(project: project, step: step)
    }
}
