import ActivityKit
import SwiftUI
import WidgetKit

private struct SproutMark: View {
    let size: CGFloat

    var body: some View {
        Image("sprout")
            .renderingMode(.original)
            .resizable()
            .scaledToFit()
            .frame(width: size, height: size)
            .accessibilityLabel("Pip")
    }
}

@main struct PipIsland: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PipFocus.self) { context in
            HStack {
                SproutMark(size: 38).accessibilityHidden(true)
                Text("Focusing with Pip")
                Spacer()
                Text(context.state.start, style: .timer).monospacedDigit()
            }
            .padding()
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { SproutMark(size: 30).accessibilityHidden(true) }
                DynamicIslandExpandedRegion(.center) { Text("Focusing with Pip") }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(context.state.start, style: .timer).font(.caption.monospacedDigit())
                }
            } compactLeading: {
                SproutMark(size: 20)
            } compactTrailing: {
                Image(systemName: "moon.fill")
            } minimal: {
                SproutMark(size: 20).accessibilityLabel("Pip focus")
            }
        }
    }
}
