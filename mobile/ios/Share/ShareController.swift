import Social
import UniformTypeIdentifiers
import UIKit
import AVFoundation

final class ShareController: SLComposeServiceViewController {
    override func viewDidLoad() {
        super.viewDidLoad()
        view.tintColor = UIColor(named: "PipAccent")
    }
    override func isContentValid() -> Bool { true }
    override func didSelectPost() {
        guard let provider = (extensionContext?.inputItems.first as? NSExtensionItem)?.attachments?.first else {
            fail("Choose a link, photo, or video to share."); return
        }
        view.isUserInteractionEnabled = false
        let note = contentText ?? ""
        Task { @MainActor in
            do {
                let (data,mime) = try await payload(provider)
                let content = mime=="text/plain" ? data + Data(("\n"+note).utf8) : data
                let queue = try CaptureQueue.shared()
                let pairing = Bridge.pairing
                let id = try queue.enqueue(content, type: mime, reason: mime == "text/plain" ? "" : note, destination: pairing?.destination)
                var removed = false
                if let pairing {
                    do { try await queue.sendPending(pairing: pairing) } catch { removed = error is PairingRemoved }
                }
                let refused = queue.refused(id), pending = queue.contains(id)
                let retry = removed ? PairingRemoved().localizedDescription : "Open Pip when the laptop is reachable. Your capture will retry."
                let notice = UIAlertController(title: refused ? "Your laptop couldn’t save this" : pending ? "Saved on this iPhone" : "Saved on your laptop",
                    message: refused ? "Share a PNG or JPEG photo, an MP4 or MOV video, or a link." :
                        pending ? retry : nil, preferredStyle: .alert)
                notice.view.tintColor = UIColor(named: "PipAccent")
                notice.addAction(UIAlertAction(title: "Done", style: .default) { _ in self.extensionContext?.completeRequest(returningItems: nil) })
                view.isUserInteractionEnabled = true
                present(notice, animated: true)
            } catch { fail(error.localizedDescription) }
        }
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
    private func fail(_ message:String) {
        view.isUserInteractionEnabled=true
        let alert=UIAlertController(title:"Couldn’t save to Pip",message:message,preferredStyle:.alert)
        alert.view.tintColor = UIColor(named: "PipAccent")
        alert.addAction(UIAlertAction(title:"OK",style:.default))
        present(alert,animated:true)
    }
}
