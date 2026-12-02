"""Read the embedded K150 eye artwork using Tk's built-in monochrome bitmap format."""
from pathlib import Path
import struct
import tkinter as tk


class EyeFrames:
    def __init__(self, master):
        source = Path(__file__).resolve().parent/"wearable"/"pip-stick"/"eyes.bin"
        data = source.read_bytes()
        magic, self.width, self.height, self.count, moods = struct.unpack_from("<4sBBBB", data)
        if magic != b"EYE1" or self.width % 8:
            raise ValueError("Unsupported Pip eye artwork.")
        self.master = master
        self.data = data
        self.stride = self.width*self.height//8
        self.start = 8 + 16*moods
        if len(data) != self.start + self.stride*self.count*moods:
            raise ValueError("Pip eye artwork is incomplete.")
        self.states = {}
        for i in range(moods):
            name, period = struct.unpack_from("<12sH2x", data, 8+16*i)
            self.states[name.rstrip(b"\0").decode()] = (i, period)
        self.cache = {}
        master.bind("<Destroy>", self.release, add="+")

    def release(self, event):
        if event.widget is self.master:
            self.cache.clear()

    def at(self, mood, elapsed):
        state, period = self.states[mood]
        index = state*self.count + int(1000*elapsed/period) % self.count
        if index not in self.cache:
            offset = self.start+self.stride*index
            body = ",".join(hex(b) for b in self.data[offset:offset+self.stride])
            xbm = (f"#define pip_width {self.width}\n#define pip_height {self.height}\n"
                   f"static char pip_bits[] = {{ {body} }};")
            self.cache[index] = tk.BitmapImage(master=self.master,data=xbm,foreground="#b4f2c9")
        return self.cache[index]
