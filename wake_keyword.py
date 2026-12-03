"""Streaming local wake detection. Only event names leave the detector process."""
import argparse
import sys
import ctypes
from ctypes import wintypes
from importlib.util import find_spec
import json
import os
from pathlib import Path
from desktop_paths import data_root
import threading
import wave


MODEL_DIR = data_root()/"PipInference"/"wake-english-20240101"
SUFFIX = "-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
FILES = ("tokens.txt", "encoder"+SUFFIX, "decoder"+SUFFIX, "joiner"+SUFFIX)
KEYWORDS = Path(__file__).with_name("wake_keywords.txt")
RATE = 16000
BLOCK = 640
STANDARD = "standard"
CAREFUL = "careful"
MODES = (STANDARD, CAREFUL)
SETUP_ACTION = "Choose Set up full desktop… in the Pip menu" if sys.platform == "darwin" else "Run Set up Pip.cmd"


def block_size(mode):
    return 160 if mode == CAREFUL else BLOCK


def microphone_recorder(mic, frames):
    # Core Audio sets the hardware buffer. SoundCard still returns the requested
    # number of 16 kHz frames to each caller after resampling.
    buffer_size = None if sys.platform == "darwin" else 2 * frames
    return mic.recorder(samplerate=RATE, blocksize=buffer_size)


def installed():
    return (all((MODEL_DIR/name).is_file() for name in FILES) and
            find_spec("sherpa_onnx") is not None and find_spec("soundcard") is not None)


def load_model(mode=STANDARD):
    import sherpa_onnx
    tokens,encoder,decoder,joiner = (str(MODEL_DIR/name) for name in FILES)
    return sherpa_onnx.KeywordSpotter(tokens=tokens, encoder=encoder, decoder=decoder, joiner=joiner,
        keywords_file=str(KEYWORDS),num_threads=1,keywords_score=1.0,keywords_threshold=.25,
        num_trailing_blanks=3 if mode == CAREFUL else 1)


def detected(model, stream, samples, rate=RATE):
    stream.accept_waveform(rate,samples)
    while model.is_ready(stream):
        model.decode_stream(stream)
        if model.get_result(stream):
            return True
    return False


def mono_input(frames):
    """Mix a float32 frames-by-channels block from WASAPI or a WAV."""
    import numpy as np
    # One non-finite sample is enough to invalidate the detector's mel features.
    if not np.isfinite(frames).all():
        frames = np.nan_to_num(frames, nan=0.0, posinf=0.0, neginf=0.0)
    if frames.shape[1] == 1:
        return frames[:, 0]
    mid = frames.mean(axis=1)
    if frames.shape[1] == 2:
        # Opposite-polarity copies of a mono microphone cancel in the average.
        # Use the difference only when it exceeds the average by 12 dB.
        side = (frames[:, 0] - frames[:, 1]) * 0.5
        if np.dot(side, side) > 16 * np.dot(mid, mid):
            return side
    return mid


def pcm_blocks(wav, mode=STANDARD):
    import numpy as np
    if wav.getsampwidth() != 2:
        raise ValueError("File input requires a PCM16 WAV.")
    rate, channels = wav.getframerate(), wav.getnchannels()
    while pcm := wav.readframes(max(1, round(rate * block_size(mode) / RATE))):
        frames = np.frombuffer(pcm, dtype="<i2").astype("float32").reshape(-1, channels)
        yield mono_input(frames) / 32768.0


def check_file(model, path, mode=STANDARD):
    stream = model.create_stream()
    with wave.open(str(path),"rb") as wav:
        rate = wav.getframerate()
        for samples in pcm_blocks(wav,mode):
            if detected(model,stream,samples,rate):
                return wav.tell()/rate
    return None


def emit(kind,text=""):
    print(json.dumps({"event":kind,"text":text}),flush=True)


def follow_owner(pid):
    if sys.platform == "darwin":
        import time
        def watch():
            while os.getppid() == pid:
                time.sleep(1)
            os._exit(0)
        threading.Thread(target=watch,daemon=True).start()
        return
    kernel=ctypes.windll.kernel32
    kernel.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD)
    kernel.OpenProcess.restype=wintypes.HANDLE
    handle=kernel.OpenProcess(0x00100000,False,pid)
    if not handle:
        raise OSError("Pip is no longer running.")
    def wait():
        kernel.WaitForSingleObject(wintypes.HANDLE(handle),wintypes.DWORD(0xffffffff))
        os._exit(0)
    threading.Thread(target=wait,daemon=True).start()


def listen(model, mode=STANDARD):
    import soundcard
    mic=soundcard.default_microphone()
    if mic is None:
        raise RuntimeError("Choose an input in Windows Sound settings.")
    stream=model.create_stream()
    frames = block_size(mode)
    with microphone_recorder(mic, frames) as recorder:
        emit("ready",mic.id)
        while True:
            samples=mono_input(recorder.record(numframes=frames))
            if detected(model,stream,samples):
                break
    emit("wake")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wave",type=Path)
    parser.add_argument("--owner",type=int)
    parser.add_argument("--mode",choices=MODES,default=STANDARD)
    args=parser.parse_args()
    try:
        if args.owner:
            follow_owner(args.owner)
        model=load_model(args.mode)
        if args.wave:
            emit("ready")
            emit("wake" if check_file(model,args.wave,args.mode) is not None else "missed")
        else:
            listen(model,args.mode)
    except Exception as error:
        emit("error",f"Wake detector unavailable: {error}")
