import CoreNFC
import CryptoKit
import Foundation

/// Each button press consumes at most one physical scan. Read-only NTAG21x docks need no payload.
final class DockReader: NSObject, NFCTagReaderSessionDelegate {
    private var reader: NFCTagReaderSession?
    private var completion: ((Result<String, Error>) -> Void)?

    func scan(_ completion: @escaping (Result<String, Error>) -> Void) {
        guard self.reader == nil else { return }
        guard NFCTagReaderSession.readingAvailable,
              let session = NFCTagReaderSession(pollingOption: .iso14443, delegate: self, queue: .main) else {
            completion(.failure(PhoneError.message("Dock scanning needs an NFC-capable iPhone.")))
            return
        }
        self.completion = completion
        reader = session
        session.alertMessage = "Hold the top of your iPhone next to your Pip dock."
        session.begin()
    }

    func tagReaderSessionDidBecomeActive(_ session: NFCTagReaderSession) {}
    func tagReaderSession(_ session: NFCTagReaderSession, didInvalidateWithError error: Error) {
        guard session === reader else { return }
        let callback = completion
        reader = nil
        completion = nil
        callback?(.failure(error))
    }
    func tagReaderSession(_ session: NFCTagReaderSession, didDetect tags: [NFCTag]) {
        guard session === reader, completion != nil else { return }
        guard tags.count == 1, case let .miFare(tag) = tags[0], tag.mifareFamily == .ultralight, !tag.identifier.isEmpty else {
            session.invalidate(errorMessage: "Use one passive NTAG dock. Move other tags away and scan again.")
            return
        }
        let id = SHA256.hash(data: tag.identifier).map { String(format: "%02x", $0) }.joined()
        let callback = completion
        completion = nil
        reader = nil
        session.alertMessage = "Dock read."
        session.invalidate()
        callback?(.success(id))
    }
}
