ENCODER = "tiny.en-encoder.int8.onnx"
DECODER = "tiny.en-decoder.int8.onnx"
TOKENS = "tiny.en-tokens.txt"
REVISION = "d026532c022fa99fd789d6b32446a1df7b6bfc43"
BASE = (
    "https://huggingface.co/csukuangfj/sherpa-onnx-whisper-tiny.en/resolve/"
    + REVISION
    + "/"
)
ASSETS = {
    ENCODER: (
        BASE,
        12937772,
        "0ce578b827c94a961aacb8fa14b02f096504b337e5c94be37c36238cbe3e8bc6",
    ),
    DECODER: (
        BASE,
        89853865,
        "06c0e6ff6348d427e51839219d1c886c18cfdf411e629e33f5e1679bff9c1527",
    ),
    TOKENS: (
        BASE,
        835554,
        "306cd27f03c1a714eca7108e03d66b7dc042abe8c258b44c199a7ed9838dd930",
    ),
}


def install_at(directory):
    if __package__:
        from .setup_local import download, lock_setup
    else:
        from setup_local import download, lock_setup
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            lock_setup(lock)
        except OSError as error:
            raise RuntimeError("English speech setup is already running.") from error
        for name in ASSETS:
            download(directory, name, ASSETS)
