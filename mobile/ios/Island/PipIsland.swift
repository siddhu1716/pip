import ActivityKit
import SwiftUI
import WidgetKit

private struct PipMark: View {
    let size: CGFloat

    var body: some View {
        PipPortrait()
            .frame(width: size, height: size)
            .accessibilityLabel("Pip")
    }
}

@main struct PipIsland: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PipFocus.self) { context in
            HStack {
                PipMark(size: 38).accessibilityHidden(true)
                Text("Focusing with Pip")
                Spacer()
                Text(context.state.start, style: .timer).monospacedDigit()
            }
            .padding()
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { PipMark(size: 30).accessibilityHidden(true) }
                DynamicIslandExpandedRegion(.center) { Text("Focusing with Pip") }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(context.state.start, style: .timer).font(.caption.monospacedDigit())
                }
            } compactLeading: {
                PipMark(size: 20)
            } compactTrailing: {
                Image(systemName: "moon.fill")
            } minimal: {
                PipMark(size: 20).accessibilityLabel("Pip focus")
            }
        }
    }
}
