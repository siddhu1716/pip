import Foundation
import ActivityKit

struct PipFocus: ActivityAttributes {
    struct ContentState: Codable, Hashable { var start: Date }
    var title: String
}
