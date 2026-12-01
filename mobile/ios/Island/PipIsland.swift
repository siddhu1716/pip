import WidgetKit
import SwiftUI
import ActivityKit

@main struct PipIsland: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for:PipFocus.self) { context in
            HStack { Image(systemName:"eyes"); Text("Focusing with Pip"); Spacer(); Text(context.state.start,style:.timer) }.padding()
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { Image(systemName:"eyes").foregroundStyle(.cyan) }
                DynamicIslandExpandedRegion(.center) { Text("Focusing with Pip") }
                DynamicIslandExpandedRegion(.trailing) { Text(context.state.start,style:.timer).font(.caption.monospacedDigit()) }
            } compactLeading: { Image(systemName:"eyes").foregroundStyle(.cyan) } compactTrailing: { Image(systemName:"moon.fill") } minimal: { Image(systemName:"eyes").foregroundStyle(.cyan) }
        }
    }
}
