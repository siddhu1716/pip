"""Mac recording, playback, and local file transcription."""
import io
from pathlib import Path
import subprocess
import sys
import wave
from datetime import datetime


def play(data):
    import sounddevice
    import numpy as np
    with wave.open(io.BytesIO(data)) as wav:
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(-1, wav.getnchannels())
        sounddevice.play(pcm, wav.getframerate(), blocking=True)


class Meeting:
    def __init__(self, directory):
        import sounddevice
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / datetime.now().strftime("meeting-%Y%m%d-%H%M%S-%f.wav")
        self.stream = sounddevice.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                                                 callback=self.record)
        try:
            self.output = wave.open(str(self.path), "wb")
            self.output.setparams((1, 2, 16000, 0, "NONE", ""))
            self.stream.start()
        except BaseException:
            self.close(discard=True)
            raise

    def record(self, data, frames, timing, status):
        self.output.writeframesraw(bytes(data))

    def close(self, discard=False):
        try:
            self.stream.close()
        finally:
            if getattr(self, "output", None):
                self.output.close()
            if discard:
                self.path.unlink(missing_ok=True)
        return self.path


def apple_speech(source, cancellation):
    helper = Path(__file__).with_name("speech-input")
    command = [str(helper)]
    pcm = None
    if isinstance(source, bytes):
        with wave.open(io.BytesIO(source)) as audio:
            if audio.getparams()[:3] != (1, 2, 16000):
                return transcribe(source, cancellation)
            pcm = audio.readframes(audio.getnframes())
    else:
        command.append(str(source))
    if helper.is_file():
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            with cancellation.track(process):
                output, _ = process.communicate(pcm)
        if cancellation.cancelled:
            return ""
        if not process.returncode and output.strip():
            return output.decode().strip()
    return transcribe(source, cancellation)


def transcribe(source, cancellation):
    import local_dictation
    if not local_dictation.installed():
        raise ValueError("Install Whisper from Saves → Memory controls → Dictation engine.")
    args = [sys.executable, "-m", "macos.audio"]
    if not isinstance(source, bytes):
        args.append(str(Path(source).resolve()))
    with subprocess.Popen(args, cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        with cancellation.track(process):
            out, error = process.communicate(source if isinstance(source, bytes) else None)
    if cancellation.cancelled:
        return ""
    if process.returncode:
        raise ValueError("Could not transcribe this audio with the local Whisper model.")
    text = out.decode("utf-8").strip()
    if not text:
        raise ValueError("Pip found no speech.")
    return text


def decode_file(source):
    import imageio_ffmpeg
    import local_dictation
    import numpy as np
    co = local_dictation.recognizer()
    result = []
    # Decode to mono 16 kHz. A spoken question stays in memory.
    data = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i",
                           "pipe:0" if isinstance(source, bytes) else source, "-ar", "16000",
                           "-ac", "1", "-f", "s16le", "pipe:1"], capture_output=True,
                          input=source if isinstance(source, bytes) else None, check=True).stdout
    samples = np.frombuffer(data, dtype="<i2")
    while samples.size:
        end = min(len(samples), 28 * 16000)
        if end < len(samples):
            # Split long speech at the quietest 100 ms in the final two seconds.
            windows = samples[end-32000:end].reshape(-1,1600).astype("float32")
            end -= 32000 - (int(np.square(windows).mean(axis=1).argmin()) * 1600 + 800)
        chunk, samples = samples[:end], samples[end:]
        if chunk.max() != chunk.min():
            stream = co.create_stream()
            stream.accept_waveform(16000, chunk.astype("float32") / 32768)
            co.decode_stream(stream)
            result.append(stream.result.text.strip())
    return " ".join(filter(None, result))


if __name__ == "__main__":
    print(decode_file(sys.argv[1] if len(sys.argv) == 2 else sys.stdin.buffer.read()))
