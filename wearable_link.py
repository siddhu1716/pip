"""The optional USB connection between Pip and its StickS3 face."""
import time

MOODS = {"idle","happy","dizzy","curious","typing","focus","listening","thinking","speaking"}
EVENTS = {b"pet", b"shake", b"revisit"}


def available_ports():
    try:
        from serial.tools.list_ports import comports
    except ImportError:
        raise ValueError("Install the optional USB dependency with py -m pip install -r wearable/requirements.txt.") from None
    devices = [p for p in comports() if p.vid is not None or p.hwid.upper().startswith("USB")]
    devices.sort(key=lambda p: (p.vid != 0x303A,p.device))
    return [(p.device, p.description) for p in devices]


def open_port(name):
    import serial
    return StickLink(serial.Serial(name, baudrate=115200, timeout=0, write_timeout=0.2))


class StickLink:
    def __init__(self, port):
        self.port = port
        self.ready = False
        self.buffer = bytearray()
        self.discard = False
        self.last_mood = ""
        self.next_hello = 0
        self.deadline = time.monotonic() + 10

    def close(self):
        self.port.close()

    def poll(self, mood):
        result = []
        now = time.monotonic()
        for byte in self.port.read(min(self.port.in_waiting, 2048)):
            if byte == 10:
                line = bytes(self.buffer).rstrip(b"\r")
                if not self.discard:
                    if line == b"PIP/1 READY":
                        self.ready = True
                        self.deadline = now + 12
                        self.last_mood = ""
                    elif self.ready and line.startswith(b"PIP/1 EVENT "):
                        event = line[12:]
                        if event in EVENTS:
                            result.append(event.decode("ascii"))
                self.buffer.clear()
                self.discard = False
            elif len(self.buffer) < 64:
                self.buffer.append(byte)
            else:
                self.discard = True
        if now >= self.deadline:
            raise ValueError("No Pip handshake. Check the COM port and the Pip USB face firmware.")
        if now >= self.next_hello:
            self.port.write(b"PIP/1 HELLO\n")
            self.next_hello = now + (5 if self.ready else 1)
        if self.ready and mood in MOODS and mood != self.last_mood:
            self.port.write(("PIP/1 MOOD " + mood + "\n").encode("ascii"))
            self.last_mood = mood
        return result
