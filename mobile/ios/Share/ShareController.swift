import BackgroundTasks
import UniformTypeIdentifiers
import UIKit
import AVFoundation

/// Save to Pip sends the shared item at once. A small card says whether it reached the laptop or waits on this iPhone.
final class ShareController: UIViewController {
    private let label = UILabel()
    private let spinner = UIActivityIndicatorView(style: .medium)
    private var started = false
    private var shown = false
    private var finished = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .clear
        view.tintColor = UIColor(named: "PipAccent")
        let card = UIView()
        card.backgroundColor = UIColor(named: "PipCard")
        card.layer.cornerRadius = 20
        card.layer.cornerCurve = .continuous
        card.layer.shadowColor = UIColor.black.cgColor
        card.layer.shadowOpacity = 0.2
        card.layer.shadowRadius = 18
        card.layer.shadowOffset = CGSize(width: 0, height: 8)
        label.text = "Sending to Pip…"
        label.font = .preferredFont(forTextStyle: .headline)
        label.adjustsFontForContentSizeCategory = true
        label.textColor = UIColor(named: "PipInk")
        label.textAlignment = .center
        label.numberOfLines = 0
        spinner.color = UIColor(named: "PipMuted")
        spinner.startAnimating()
        let stack = UIStackView(arrangedSubviews: [spinner, label])
        stack.axis = .vertical
        stack.alignment = .center
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        card.translatesAutoresizingMaskIntoConstraints = false
        card.addSubview(stack)
        view.addSubview(card)
        let width = card.widthAnchor.constraint(equalToConstant: 300)
        width.priority = .defaultHigh
        NSLayoutConstraint.activate([
            width,
            card.leadingAnchor.constraint(greaterThanOrEqualTo: view.layoutMarginsGuide.leadingAnchor),
            card.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            card.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            stack.topAnchor.constraint(equalTo: card.topAnchor, constant: 24),
            stack.bottomAnchor.constraint(equalTo: card.bottomAnchor, constant: -24),
            stack.leadingAnchor.constraint(equalTo: card.leadingAnchor, constant: 24),
            stack.trailingAnchor.constraint(equalTo: card.trailingAnchor, constant: -24),
        ])
        view.addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(finish)))
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        guard !started else { return }
        started = true
        Task { await send() }
    }

    /// Keeps the item on this iPhone first, then tries the laptop for up to 8 seconds.
    private func send() async {
        let item = extensionContext?.inputItems.first as? NSExtensionItem
        guard let provider = item?.attachments?.first else {
            show("Choose a link, photo, or video to share.", for: 2.5)
            return
        }
        guard let pairing = Bridge.pairing else {
            show(ChatRule.pairFirst, for: 2.5)
            return
        }
        do {
            let (data, mime) = try await payload(provider)
            // With no note to type, a caption shared with the item, such as a reel's, travels with it.
            let caption = item?.attributedContentText?.string.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            let queue = try CaptureQueue.shared()
            let history = try ChatHistory.shared()
            let id: UUID
            if mime == "text/plain" {
                var text = String(decoding: data, as: UTF8.self)
                if !caption.isEmpty && !text.contains(caption) { text += "\n" + caption }
                id = try queue.enqueue(Data(text.utf8), type: mime, reason: "", destination: pairing.destination)
                _ = try? history.append(ChatEntry(sender: .me, text: text, link: ChatRule.linkHost(text), capture: id, delivery: .waiting))
            } else {
                var note = caption
                while note.utf8.count > 4096 { note.removeLast() }
                id = try queue.enqueue(data, type: mime, reason: note, destination: pairing.destination)
                let video = mime.hasPrefix("video/")
                _ = try? history.append(ChatEntry(sender: .me, text: note, media: video ? .video : .image, size: data.count,
                                                  capture: id, delivery: .waiting),
                                        thumbnail: video ? nil : ChatRule.thumbnail(data))
            }
            let removed = await deliver(queue, history, pairing)
            if queue.refused(id) {
                show("Your laptop couldn’t save this.", for: 2.5)
            } else if !queue.contains(id) {
                show("Sent to Pip ✓", for: 1)
            } else {
                // Pip registers this refresh and sends what waits when iOS runs it.
                let request = BGAppRefreshTaskRequest(identifier: Bridge.deliveryTask)
                request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
                try? BGTaskScheduler.shared.submit(request)
                show(removed ? "Saved. Pair Pip with your laptop again to send it." : "Saved. Pip will send it when your laptop is awake.", for: 1.5)
            }
        } catch {
            show(error.localizedDescription, for: 2.5)
        }
    }

    /// Sends what waits for the paired laptop, giving up after 8 seconds. Returns whether the laptop removed this phone.
    private func deliver(_ queue: CaptureQueue, _ history: ChatHistory, _ pairing: Pairing) async -> Bool {
        let attempt = Task { try await history.deliver(queue, pairing: pairing) }
        let deadline = Task {
            try await Task.sleep(for: .seconds(8))
            attempt.cancel()
        }
        let result = await attempt.result
        deadline.cancel()
        if case .failure(let error) = result { return error is PairingRemoved }
        return false
    }

    private func show(_ text: String, for seconds: Double) {
        spinner.stopAnimating()
        label.text = text
        UIAccessibility.post(notification: .announcement, argument: text)
        shown = true
        Task {
            try? await Task.sleep(for: .seconds(seconds))
            finish()
        }
    }

    /// Closes the card once it has said what happened, after a moment or on a tap.
    @objc private func finish() {
        guard shown, !finished else { return }
        finished = true
        extensionContext?.completeRequest(returningItems: nil)
    }

    private func payload(_ p:NSItemProvider) async throws -> (Data,String) {
        if p.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            let item = try await p.loadItem(forTypeIdentifier:UTType.url.identifier,options:nil)
            if let url = item as? URL, ["http","https"].contains(url.scheme ?? "") { return (Data(url.absoluteString.utf8),"text/plain") }
        }
        if p.hasItemConformingToTypeIdentifier(UTType.movie.identifier) {
            let url = try await movieFile(p)
            defer {try? FileManager.default.removeItem(at:url)}
            let size = try url.resourceValues(forKeys:[.fileSizeKey]).fileSize ?? Int.max
            guard size<=64*1024*1024 else {throw issue("Share a video under 64 MB, or send its link.")}
            return (try Data(contentsOf:url, options:.mappedIfSafe), url.pathExtension.lowercased()=="mov" ? "video/quicktime" : "video/mp4")
        }
        if p.hasItemConformingToTypeIdentifier(UTType.image.identifier) {
            // Like Android, send a PNG or JPEG as shared so the laptop keeps and reads the original pixels.
            for (kind, mime, signature) in [(UTType.png, "image/png", Data([0x89, 0x50, 0x4e, 0x47])),
                                            (UTType.jpeg, "image/jpeg", Data([0xff, 0xd8, 0xff]))]
            where p.hasItemConformingToTypeIdentifier(kind.identifier) {
                if let data = try? await original(p, kind), data.starts(with: signature), data.count <= 16*1024*1024 {
                    return (data, mime)
                }
            }
            let item = try await p.loadItem(forTypeIdentifier:UTType.image.identifier,options:nil)
            let image: UIImage?
            if let value = item as? UIImage {image=value}
            else if let value = item as? URL {image=UIImage(contentsOfFile:value.path)}
            else if let value = item as? Data {image=UIImage(data:value)}
            else {image=nil}
            guard let jpeg=image?.jpegData(compressionQuality:0.85), jpeg.count<=16*1024*1024 else {throw issue("Choose a smaller photo.")}
            return (jpeg,"image/jpeg")
        }
        if p.hasItemConformingToTypeIdentifier(UTType.plainText.identifier),
           let text=(try await p.loadItem(forTypeIdentifier:UTType.plainText.identifier,options:nil)) as? String {
            return (Data(text.utf8),"text/plain")
        }
        throw issue("Share one link, photo, or MP4/MOV.")
    }
    private func original(_ p: NSItemProvider, _ kind: UTType) async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            _ = p.loadDataRepresentation(forTypeIdentifier: kind.identifier) { data, error in
                if let data { continuation.resume(returning: data) }
                else { continuation.resume(throwing: error ?? URLError(.cannotDecodeContentData)) }
            }
        }
    }
    private func movieFile(_ p:NSItemProvider) async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            p.loadFileRepresentation(forTypeIdentifier:UTType.movie.identifier) { original,error in
                guard let original else { continuation.resume(throwing:error ?? self.issue("Video unavailable."));return }
                let copy=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString).appendingPathExtension(original.pathExtension)
                do {try FileManager.default.copyItem(at:original,to:copy);continuation.resume(returning:copy)}
                catch {continuation.resume(throwing:error)}
            }
        }
    }
    private func issue(_ message:String)->NSError {NSError(domain:"Pip",code:1,userInfo:[NSLocalizedDescriptionKey:message])}
}
