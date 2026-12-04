import Foundation
import AVFoundation
import Speech

// The caller supplies mono 16 kHz PCM for a question, or a file URL for a meeting.
let args = Array(CommandLine.arguments.dropFirst())
if args == ["--languages"] {
    let languages = SFSpeechRecognizer.supportedLocales().filter {
        SFSpeechRecognizer(locale: $0)?.supportsOnDeviceRecognition == true
    }.map { $0.identifier.replacingOccurrences(of: "_", with: "-") }.sorted()
    print(languages.joined(separator: "\n"))
    exit(0)
}
let useLocale = args.count == 2 && args[0] == "--pcm-language"
let locale = useLocale && args[1] != "auto" ? Locale(identifier: args[1]) : Locale.current
let recognizer = SFSpeechRecognizer(locale: locale)
guard let recognizer, recognizer.supportsOnDeviceRecognition else { exit(2) }
var task: SFSpeechRecognitionTask?
SFSpeechRecognizer.requestAuthorization { status in
    guard status == .authorized else { exit(3) }
    let request: SFSpeechRecognitionRequest
    if args.count == 1 {
        request = SFSpeechURLRecognitionRequest(url: URL(fileURLWithPath: CommandLine.arguments[1]))
    } else {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        guard !data.isEmpty, data.count % 2 == 0,
              let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: false),
              let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(data.count / 2)),
              let samples = buffer.int16ChannelData?[0] else { exit(4) }
        buffer.frameLength = buffer.frameCapacity
        data.copyBytes(to: UnsafeMutableRawBufferPointer(start: samples, count: data.count))
        let live = SFSpeechAudioBufferRecognitionRequest()
        live.append(buffer)
        live.endAudio()
        request = live
    }
    request.requiresOnDeviceRecognition = true
    request.shouldReportPartialResults = false
    task = recognizer.recognitionTask(with: request) { result, error in
        if let result, result.isFinal {
            print(result.bestTranscription.formattedString)
            exit(0)
        }
        if error != nil { exit(5) }
    }
}
RunLoop.main.run()
