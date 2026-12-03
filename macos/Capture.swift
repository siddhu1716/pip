import AppKit
import ScreenCaptureKit

// Return a PNG over stdout. No full-screen image is written to the library or a temp file.
@main struct Capture {
    static func main() async {
        if Array(CommandLine.arguments.dropFirst()) == ["permission"] {
            exit(CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() ? 0 : 3)
        }
        guard CommandLine.arguments.count == 3, let id = UInt32(CommandLine.arguments[2]) else { exit(2) }
        let window = CommandLine.arguments[1] == "window"
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else { exit(3) }
        do {
            let image: CGImage
            if #available(macOS 14.0, *) {
                let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
                let filter: SCContentFilter
                let size: CGSize
                if window {
                    guard let w = content.windows.first(where: { $0.windowID == id }) else { exit(4) }
                    filter = SCContentFilter(desktopIndependentWindow: w)
                    size = w.frame.size
                } else {
                    guard let display = content.displays.first(where: { $0.displayID == id }) else { exit(4) }
                    filter = SCContentFilter(display: display, excludingWindows: [])
                    size = display.frame.size
                }
                let config = SCStreamConfiguration()
                config.width = max(1, Int(size.width))
                config.height = max(1, Int(size.height))
                config.showsCursor = false
                image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
            } else {
                let capture = window
                    ? CGWindowListCreateImage(.null, .optionIncludingWindow, id, [.boundsIgnoreFraming, .nominalResolution])
                    : CGDisplayCreateImage(id)
                guard let capture else { exit(4) }
                image = capture
            }
            guard let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else { exit(5) }
            FileHandle.standardOutput.write(png)
        } catch { exit(6) }
    }
}
