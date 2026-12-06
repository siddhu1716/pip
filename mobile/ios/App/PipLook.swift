import SwiftUI

/// Choose your Pip: the same three looks as the website and Pip Desk. Pip is the default.
enum PipLook: String, CaseIterable, Identifiable {
    case pip, sprout, robot
    static let key = "pipLook"
    /// One store for every view, so a choice in Settings redraws the chat at once.
    static let store = Bridge.defaults
    var id: String { rawValue }
    var name: String {
        switch self {
        case .pip: return "Pip"
        case .sprout: return "Sprout"
        case .robot: return "Robot"
        }
    }
}

/// Pip as chosen on this iPhone, kept in the app group.
struct PipPortrait: View {
    @AppStorage(PipLook.key, store: PipLook.store) private var look: PipLook = .pip
    var body: some View { PipFace(look: look) }
}

/// Settings: one of the three looks for this iPhone.
struct LookChoice: View {
    @AppStorage(PipLook.key, store: PipLook.store) private var look: PipLook = .pip
    var body: some View {
        HStack(spacing: 8) {
            ForEach(PipLook.allCases) { option in
                Button { look = option } label: {
                    VStack(spacing: 4) {
                        PipFace(look: option).frame(width: 44, height: 44).accessibilityHidden(true)
                        Text(option.name).font(.subheadline.weight(.semibold))
                    }
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .padding(.vertical, 8)
                    .foregroundStyle(look == option ? Color("PipPine") : Color("PipInk"))
                    .background(RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(look == option ? Color("PipPear") : Color("PipPaper")))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.borderless)
                .accessibilityAddTraits(look == option ? .isSelected : [])
            }
        }
    }
}

/// One look. Pip and Robot are the website's shapes in its 200 × 200 box. Sprout is the rendered portrait.
struct PipFace: View {
    let look: PipLook
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if look == .sprout {
            Image("PipPortrait").resizable().scaledToFit()
        } else {
            GeometryReader { space in
                let scale = min(space.size.width, space.size.height) / 200
                ZStack {
                    if look == .pip { seed(scale) } else { robot(scale) }
                }
            }
            .aspectRatio(1, contentMode: .fit)
        }
    }

    private var shadow: Color { scheme == .dark ? Color.black.opacity(0.35) : Color("PipInk").opacity(0.08) }

    @ViewBuilder private func seed(_ scale: CGFloat) -> some View {
        Drawn(outline: Path(ellipseIn: CGRect(x: 50, y: 179, width: 100, height: 14))).fill(shadow)
        Drawn(outline: Outline.leaf).fill(rgb(0x2f6b42))
        Drawn(outline: Outline.lightLeaf).fill(rgb(0x63a84d))
        Drawn(outline: Outline.seed).fill(rgb(0xa9d470))
        Drawn(outline: Outline.rounded([(70, 102, 20, 30, 10), (110, 102, 20, 30, 10)])).fill(rgb(0x15241e))
        Drawn(outline: Path { glints in
            glints.addEllipse(in: CGRect(x: 79.6, y: 107.6, width: 6.8, height: 6.8))
            glints.addEllipse(in: CGRect(x: 119.6, y: 107.6, width: 6.8, height: 6.8))
        }).fill(Color.white)
        Drawn(outline: Outline.mouth).stroke(rgb(0x15241e), style: StrokeStyle(lineWidth: 3.4 * scale, lineCap: .round))
    }

    @ViewBuilder private func robot(_ scale: CGFloat) -> some View {
        Drawn(outline: Path(ellipseIn: CGRect(x: 44, y: 182, width: 112, height: 12))).fill(shadow)
        Drawn(outline: Outline.rounded([(48, 166, 104, 18, 9), (90, 146, 20, 24, 6)])).fill(Color("PipLine"))
        Drawn(outline: Outline.antenna).fill(rgb(0x2f6b42))
        Drawn(outline: Outline.rounded([(30, 40, 140, 112, 38)])).fill(scheme == .dark ? rgb(0x24493f) : Color("PipPine"))
        Drawn(outline: Outline.rounded([(42, 52, 116, 88, 28)])).fill(scheme == .dark ? rgb(0x0a1814) : rgb(0x0b1d18))
        Drawn(outline: Outline.rounded([(72, 80, 16, 30, 8), (112, 80, 16, 30, 8)])).fill(Color("PipPear"))
            .shadow(color: rgb(0xd9f493).opacity(0.7), radius: 5 * scale)
    }
}

private func rgb(_ hex: UInt32) -> Color {
    Color(red: Double(hex >> 16 & 0xff) / 255, green: Double(hex >> 8 & 0xff) / 255, blue: Double(hex & 0xff) / 255)
}

/// A path in the 200 × 200 box, scaled to the middle of the space it's given.
private struct Drawn: Shape {
    let outline: Path
    func path(in rect: CGRect) -> Path {
        let side = min(rect.width, rect.height)
        return outline.applying(CGAffineTransform(translationX: rect.midX - side / 2, y: rect.midY - side / 2)
            .scaledBy(x: side / 200, y: side / 200))
    }
}

/// The website's SVG paths, written out with absolute points.
private enum Outline {
    static func rounded(_ boxes: [(CGFloat, CGFloat, CGFloat, CGFloat, CGFloat)]) -> Path {
        Path { path in
            for (x, y, width, height, radius) in boxes {
                path.addRoundedRect(in: CGRect(x: x, y: y, width: width, height: height),
                                    cornerSize: CGSize(width: radius, height: radius), style: .circular)
            }
        }
    }
    // M100 56c46 0 70 38 70 74 0 32-30 50-70 50s-70-18-70-50c0-36 24-74 70-74z
    static let seed = Path { path in
        path.move(to: CGPoint(x: 100, y: 56))
        path.addCurve(to: CGPoint(x: 170, y: 130), control1: CGPoint(x: 146, y: 56), control2: CGPoint(x: 170, y: 94))
        path.addCurve(to: CGPoint(x: 100, y: 180), control1: CGPoint(x: 170, y: 162), control2: CGPoint(x: 140, y: 180))
        path.addCurve(to: CGPoint(x: 30, y: 130), control1: CGPoint(x: 60, y: 180), control2: CGPoint(x: 30, y: 162))
        path.addCurve(to: CGPoint(x: 100, y: 56), control1: CGPoint(x: 30, y: 94), control2: CGPoint(x: 54, y: 56))
        path.closeSubpath()
    }
    // M100 60C92 40 72 30 52 34c6 18 24 28 48 26z
    static let leaf = Path { path in
        path.move(to: CGPoint(x: 100, y: 60))
        path.addCurve(to: CGPoint(x: 52, y: 34), control1: CGPoint(x: 92, y: 40), control2: CGPoint(x: 72, y: 30))
        path.addCurve(to: CGPoint(x: 100, y: 60), control1: CGPoint(x: 58, y: 52), control2: CGPoint(x: 76, y: 62))
        path.closeSubpath()
    }
    // M101 60c7-14 23-20 39-16-6 12-20 18-39 16z
    static let lightLeaf = Path { path in
        path.move(to: CGPoint(x: 101, y: 60))
        path.addCurve(to: CGPoint(x: 140, y: 44), control1: CGPoint(x: 108, y: 46), control2: CGPoint(x: 124, y: 40))
        path.addCurve(to: CGPoint(x: 101, y: 60), control1: CGPoint(x: 134, y: 56), control2: CGPoint(x: 120, y: 62))
        path.closeSubpath()
    }
    // M92 146q8 7 16 0
    static let mouth = Path { path in
        path.move(to: CGPoint(x: 92, y: 146))
        path.addQuadCurve(to: CGPoint(x: 108, y: 146), control: CGPoint(x: 100, y: 153))
    }
    // M100 44c-6-16-22-24-38-21 5 14 19 22 38 21z
    static let antenna = Path { path in
        path.move(to: CGPoint(x: 100, y: 44))
        path.addCurve(to: CGPoint(x: 62, y: 23), control1: CGPoint(x: 94, y: 28), control2: CGPoint(x: 78, y: 20))
        path.addCurve(to: CGPoint(x: 100, y: 44), control1: CGPoint(x: 67, y: 37), control2: CGPoint(x: 81, y: 45))
        path.closeSubpath()
    }
}
