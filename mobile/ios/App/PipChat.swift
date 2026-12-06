import PhotosUI
import SwiftUI
import UIKit

/// Home: one chat with Pip. What you send goes to your paired laptop and waits on this iPhone while the laptop sleeps.
/// Words ending in a question mark ask the laptop instead.
struct PipChat: View {
    @EnvironmentObject var focus: PhoneFocus
    @ObservedObject private var delivery = CaptureDelivery.shared
    @Binding var settings: Bool
    @State private var text = ""
    @State private var attachment: Attachment?
    @State private var preparing = false
    @State private var asking = 0
    @State private var library = false
    @State private var camera = false
    @State private var picked: PhotosPickerItem?

    var body: some View {
        VStack(spacing: 0) {
            header
            if delivery.entries.isEmpty && asking == 0 { welcome } else { thread }
            composer
        }
        .background(Color("PipPaper"))
        .photosPicker(isPresented: $library, selection: $picked, matching: .any(of: [.images, .videos]),
                      preferredItemEncoding: .current)
        .onChange(of: picked) { _, item in
            guard let item else { return }
            picked = nil
            prepare(item)
        }
        .fullScreenCover(isPresented: $camera) {
            CameraPicker { image in
                camera = false
                guard let image else { return }
                do { attachment = try Attachment.camera(image) }
                catch { delivery.say(.reply(error.localizedDescription)) }
            }
            .ignoresSafeArea()
        }
    }

    private var status: String {
        ChatRule.status(laptop: focus.laptop?.displayName, sending: !delivery.sending.isEmpty, waiting: delivery.pending,
                        stalled: delivery.stalled, contacted: delivery.contacted)
    }

    private var canSend: Bool { !preparing && ChatRule.canSend(text, attached: attachment != nil) }

    private var header: some View {
        HStack(spacing: 8) {
            if focus.laptop == nil {
                Button { settings = true } label: { identity }
                    .buttonStyle(.plain)
            } else {
                identity
            }
            Spacer(minLength: 0)
            Button { settings = true } label: {
                Image(systemName: "gearshape")
                    .font(.title3)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .foregroundStyle(Color("PipInk"))
            .accessibilityLabel("Settings")
        }
        .padding(.leading, 16)
        .padding(.trailing, 6)
        .padding(.vertical, 6)
        .overlay(alignment: .bottom) { Color("PipLine").frame(height: 0.5) }
    }

    private var identity: some View {
        HStack(spacing: 10) {
            Image("PipPortrait")
                .resizable()
                .scaledToFit()
                .padding(4)
                .frame(width: 40, height: 40)
                .background(Circle().fill(Color("PipPear")))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text("Pip")
                    .font(.system(.title3, design: .serif, weight: .bold))
                    .foregroundStyle(Color("PipInk"))
                Text(status)
                    .font(.footnote)
                    .foregroundStyle(Color("PipMuted"))
                    .lineLimit(1)
            }
        }
        .frame(minHeight: 44)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    private var welcome: some View {
        GeometryReader { space in
            ScrollView {
                VStack(spacing: 14) {
                    Image("PipPortrait")
                        .resizable()
                        .scaledToFit()
                        .padding(14)
                        .frame(width: 104, height: 104)
                        .background(Circle().fill(Color("PipPear")))
                        .accessibilityHidden(true)
                    Text("Send Pip anything")
                        .font(.system(.title2, design: .serif, weight: .bold))
                        .foregroundStyle(Color("PipInk"))
                    Text("Screenshots, reels, links and notes go to your laptop. Ask a question to find them later.")
                        .foregroundStyle(Color("PipMuted"))
                        .multilineTextAlignment(.center)
                    if focus.laptop == nil {
                        Button { settings = true } label: {
                            Text("Pair with your laptop")
                                .font(.headline)
                                .foregroundStyle(Color("PipPaper"))
                                .padding(.horizontal, 28)
                                .frame(minHeight: 50)
                                .background(Capsule().fill(Color("PipAccent")))
                        }
                        .padding(.top, 6)
                    }
                }
                .padding(32)
                .frame(maxWidth: .infinity, minHeight: space.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
            .scrollDismissesKeyboard(.interactively)
        }
    }

    private var thread: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 12) {
                    ForEach(delivery.entries) { entry in
                        ChatBubble(entry: entry, thumbnail: delivery.thumbnail(entry),
                                   sending: entry.capture.map { delivery.sending.contains($0) } ?? false,
                                   pair: { settings = true },
                                   remove: { Task { await delivery.remove(entry) } })
                            .id(entry.id)
                    }
                    if asking > 0 {
                        ThinkingBubble().id("thinking")
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 16)
            }
            .defaultScrollAnchor(.bottom)
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: delivery.entries.last?.id) { _, last in
                guard let last else { return }
                withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo(last, anchor: .bottom) }
            }
            .onChange(of: asking) { _, count in
                guard count > 0 else { return }
                withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("thinking", anchor: .bottom) }
            }
        }
    }

    private var composer: some View {
        VStack(alignment: .leading, spacing: 8) {
            if preparing {
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Adding…").font(.subheadline).foregroundStyle(Color("PipMuted"))
                }
                .padding(.horizontal, 10)
                .frame(minHeight: 44)
            } else if let attachment {
                chip(attachment)
            }
            HStack(alignment: .bottom, spacing: 4) {
                attach
                TextField("Message Pip", text: $text, axis: .vertical)
                    .lineLimit(1...5)
                    .foregroundStyle(Color("PipInk"))
                    .accessibilityLabel("Message")
                    .padding(.horizontal, 14)
                    .padding(.vertical, 11)
                    .background(Color("PipPaper"), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
                    .overlay { RoundedRectangle(cornerRadius: 22, style: .continuous).strokeBorder(Color("PipLine")) }
                Button { send() } label: {
                    Image(systemName: "arrow.up.circle.fill")
                        .font(.system(size: 34))
                        .symbolRenderingMode(.palette)
                        .foregroundStyle(Color("PipPaper"), Color(canSend ? "PipAccent" : "PipLine"))
                        .frame(width: 44, height: 44)
                }
                .disabled(!canSend)
                .accessibilityLabel("Send")
            }
        }
        .padding(8)
        .background(Color("PipCard"))
        .overlay(alignment: .top) { Color("PipLine").frame(height: 0.5) }
    }

    private var attach: some View {
        Menu {
            // The Simulator and some iPads have no camera.
            if UIImagePickerController.isSourceTypeAvailable(.camera) {
                Button { camera = true } label: { Label("Take photo", systemImage: "camera") }
            }
            Button { library = true } label: { Label("Photo or video", systemImage: "photo.on.rectangle") }
        } label: {
            Image(systemName: "plus")
                .font(.title3.weight(.semibold))
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .accessibilityLabel("Attach")
        .disabled(preparing)
    }

    private func chip(_ attachment: Attachment) -> some View {
        HStack(spacing: 10) {
            Group {
                if let preview = attachment.preview {
                    Image(uiImage: preview).resizable().scaledToFill()
                } else {
                    Image(systemName: attachment.isVideo ? "video.fill" : "photo").foregroundStyle(Color("PipMuted"))
                }
            }
            .frame(width: 40, height: 40)
            .background(Color("PipPaper"))
            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            .accessibilityHidden(true)
            Text(attachment.name)
                .font(.subheadline)
                .foregroundStyle(Color("PipInk"))
                .lineLimit(1)
            Spacer(minLength: 0)
            Button { self.attachment = nil } label: {
                Image(systemName: "xmark.circle.fill")
                    .font(.title3)
                    .foregroundStyle(Color("PipMuted"))
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel("Remove attachment")
        }
        .padding(.leading, 4)
        .background(Color("PipPaper"), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    private func prepare(_ item: PhotosPickerItem) {
        preparing = true
        Task {
            do {
                attachment = try await Attachment.load(item)
            } catch {
                delivery.say(.reply((error as? PhoneError)?.errorDescription ?? "Pip couldn’t open that. Try another photo or video."))
            }
            preparing = false
        }
    }

    /// A question goes to the laptop now and is never queued. Anything else is kept on this iPhone, then sent.
    private func send() {
        guard canSend else { return }
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let pairing = Bridge.pairing else {
            delivery.say(.reply(ChatRule.pairFirst, action: .pair))
            return
        }
        if ChatRule.isQuestion(words, attached: attachment != nil) {
            text = ""
            delivery.say(ChatEntry(sender: .me, text: words))
            asking += 1
            Task {
                let answer = await ChatRule.answer(words, pairing: pairing)
                asking -= 1
                delivery.heard(answer.reply, reached: answer.reached)
            }
            return
        }
        do {
            try delivery.capture(words, attachment: attachment, pairing: pairing)
            text = ""
            attachment = nil
        } catch {
            delivery.say(.reply(error.localizedDescription))
        }
    }
}

/// One message. Yours sit on the right in the accent color, Pip's on the left on a card.
private struct ChatBubble: View {
    let entry: ChatEntry
    let thumbnail: URL?
    let sending: Bool
    let pair: () -> Void
    let remove: () -> Void
    @Environment(\.colorScheme) private var scheme

    private var mine: Bool { entry.sender == .me }
    /// The accent is pine in light mode and pear in dark mode, so your words switch from paper white to pine.
    private var ink: Color { Color(mine ? (scheme == .dark ? "PipPine" : "PipOnPine") : "PipInk") }

    var body: some View {
        VStack(alignment: mine ? .trailing : .leading, spacing: 4) {
            VStack(alignment: .leading, spacing: 6) {
                if entry.media == .image {
                    ChatThumbnail(url: thumbnail, size: entry.size)
                } else if entry.media == .video {
                    Label("Video · " + ChatBubble.size(entry.size), systemImage: "video.fill")
                        .font(.subheadline.weight(.semibold))
                }
                if !entry.text.isEmpty {
                    Text(entry.text).textSelection(.enabled)
                }
                if let link = entry.link {
                    Text(link).font(.footnote).opacity(0.8)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .foregroundStyle(ink)
            .background(Color(mine ? "PipAccent" : "PipCard"), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .overlay {
                if !mine { RoundedRectangle(cornerRadius: 18, style: .continuous).strokeBorder(Color("PipLine"), lineWidth: 0.5) }
            }
            if entry.action == .pair {
                Button(action: pair) {
                    Text("Pair with your laptop")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Color("PipAccent"))
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                }
            }
            if mine && entry.capture != nil { progress }
        }
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
        .padding(mine ? .leading : .trailing, 44)
    }

    @ViewBuilder private var progress: some View {
        switch entry.delivery {
        case .refused?:
            HStack(spacing: 2) {
                Text("Your laptop couldn’t save this").foregroundStyle(Color("PipMuted"))
                Button(role: .destructive, action: remove) {
                    Text("Remove")
                        .padding(.horizontal, 8)
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                }
            }
            .font(.caption)
        case .delivered?:
            Text("Delivered ✓").font(.caption).foregroundStyle(Color("PipMuted"))
        default:
            Text(sending ? "Sending…" : "Waiting").font(.caption).foregroundStyle(Color("PipMuted"))
        }
    }

    static func size(_ bytes: Int?) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(bytes ?? 0), countStyle: .file)
    }
}

/// A photo's thumbnail, at most 220 points wide.
private struct ChatThumbnail: View {
    let url: URL?
    let size: Int?
    @State private var image: UIImage?

    var body: some View {
        Group {
            if let image {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
                    .frame(maxWidth: 220, maxHeight: 300)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            } else {
                Label("Photo · " + ChatBubble.size(size), systemImage: "photo")
                    .font(.subheadline.weight(.semibold))
            }
        }
        .accessibilityLabel("Photo")
        .task(id: url) { image = url.flatMap { UIImage(contentsOfFile: $0.path) } }
    }
}

/// Pip is waiting for the laptop's answer.
private struct ThinkingBubble: View {
    var body: some View {
        ProgressView()
            .tint(Color("PipMuted"))
            .padding(.horizontal, 18)
            .padding(.vertical, 12)
            .background(Color("PipCard"), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityLabel("Pip is asking your laptop")
    }
}
