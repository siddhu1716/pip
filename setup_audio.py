"""One bounded, local microphone check for the setup window."""
import sys

from question_audio import input_blocks
import wake_keyword as wake


def check(mode, fixture=None, ready=lambda: None):
    import numpy as np
    practice = mode == "practice"
    if practice and not wake.installed():
        raise ValueError("Install the offline wake model to practice, or continue with typing.")
    if practice:
        model = wake.load_model()
        stream = model.create_stream()
    with input_blocks(fixture) as read:
        first = read()
        if not first:
            raise ValueError("Pip received no sound from this input.")
        ready()
        if not practice:
            return True
        # Start the timed take only after the input device and detector are ready.
        for _ in range(4 * wake.RATE // wake.BLOCK):
            samples = np.frombuffer(read(), dtype="<i2").astype("float32") / 32768
            if wake.detected(model, stream, samples):
                return True
    return wake.detected(model, stream, np.zeros(wake.RATE // 2, dtype="float32"))


if __name__ == "__main__":
    try:
        heard = check(sys.argv[1], ready=lambda: print("ready", flush=True))
        print("heard" if heard else "missed", flush=True)
    except Exception as exc:
        print("error " + str(exc), flush=True)
        sys.exit(1)
