import CoreTransferable
import PhotosUI
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// A photo or video waiting in the composer.
struct Attachment {
    let data: Data
    let type: String
    let preview: UIImage?

    var isVideo: Bool { type.hasPrefix("video/") }
    var name: String {
        (isVideo ? "Video" : "Photo") + " · " + ByteCountFormatter.string(fromByteCount: Int64(data.count), countStyle: .file)
    }

    /// A PNG or JPEG goes as it is, so the laptop reads the original pixels. Other pictures, such as HEIC, become JPEG.
    static func photo(_ data: Data) throws -> Attachment {
        var bytes = data
        let type: String
        if data.starts(with: [0x89, 0x50, 0x4e, 0x47]) {
            type = "image/png"
        } else if data.starts(with: [0xff, 0xd8, 0xff]) {
            type = "image/jpeg"
        } else if let jpeg = UIImage(data: data)?.jpegData(compressionQuality: 0.9) {
            bytes = jpeg
            type = "image/jpeg"
        } else {
            throw PhoneError.message("Pip couldn’t read that photo. Choose a PNG or JPEG.")
        }
        guard bytes.count <= 16 * 1024 * 1024 else { throw PhoneError.message("Choose a smaller photo.") }
        return Attachment(data: bytes, type: type, preview: ChatRule.thumbnail(bytes, side: 132).flatMap { UIImage(data: $0) })
    }

    /// A photo or video chosen in the library. The laptop accepts MP4 and MOV videos up to 64 MB.
    static func load(_ item: PhotosPickerItem) async throws -> Attachment {
        let types = item.supportedContentTypes
        if !types.contains(where: { $0.conforms(to: .movie) }) {
            guard let data = try await item.loadTransferable(type: Data.self) else {
                throw PhoneError.message("Pip couldn’t open that photo.")
            }
            return try photo(data)
        }
        guard let kind = types.first(where: { $0.conforms(to: .quickTimeMovie) || $0.conforms(to: .mpeg4Movie) }) else {
            throw PhoneError.message("Choose an MP4 or MOV video.")
        }
        guard let movie = try await item.loadTransferable(type: PickedMovie.self) else {
            throw PhoneError.message("Pip couldn’t open that video.")
        }
        defer { try? FileManager.default.removeItem(at: movie.url) }
        let size = try movie.url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? Int.max
        guard size <= 64 * 1024 * 1024 else { throw PhoneError.message("Choose a video under 64 MB, or send its link.") }
        // Mapped rather than read into memory. The mapping stays readable after the copy is removed.
        let data = try Data(contentsOf: movie.url, options: .mappedIfSafe)
        return Attachment(data: data, type: kind.conforms(to: .quickTimeMovie) ? "video/quicktime" : "video/mp4", preview: nil)
    }

    /// A photo just taken with the camera, as a JPEG.
    static func camera(_ image: UIImage) throws -> Attachment {
        guard let jpeg = image.jpegData(compressionQuality: 0.9) else {
            throw PhoneError.message("Pip couldn’t keep that photo. Take it again.")
        }
        return try photo(jpeg)
    }
}

/// The system camera, for one photo. It opens only when the owner chooses Take photo.
struct CameraPicker: UIViewControllerRepresentable {
    let done: (UIImage?) -> Void

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(done: done) }

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let done: (UIImage?) -> Void
        init(done: @escaping (UIImage?) -> Void) { self.done = done }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            done(info[.originalImage] as? UIImage)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { done(nil) }
    }
}

/// A video from the library, copied to a temporary file that `Attachment.load` removes after reading it.
struct PickedMovie: Transferable {
    let url: URL

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in
            SentTransferredFile(movie.url)
        } importing: { received in
            let copy = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                .appendingPathExtension(received.file.pathExtension)
            try FileManager.default.copyItem(at: received.file, to: copy)
            return PickedMovie(url: copy)
        }
    }
}
