"""Build the 1-bit landscape eye artwork used by both the StickS3 and its simulator."""
from pathlib import Path
import math
import struct
from PIL import Image, ImageDraw

W, H, FRAMES = 160, 80, 16
MOODS = {"idle":195, "happy":90, "dizzy":65, "curious":105, "typing":70,
         "focus":185, "listening":115, "thinking":140, "speaking":85}
LSB = bytes(int(f"{b:08b}"[::-1], 2) for b in range(256))


def frame(mood, i):
    image = Image.new("1", (W, H))
    draw = ImageDraw.Draw(image)
    phase = 2*math.pi*i/FRAMES
    for side, cx in enumerate((43, 117)):
        cy = 40
        if mood == "dizzy":
            points = []
            for step in range(85):
                angle = step*0.155+phase*(1 if side else -1)
                radius = 1+step*0.275
                points.append((round(cx+radius*math.cos(angle)), round(cy+radius*math.sin(angle))))
            draw.line(points, fill=1, width=4, joint="curve")
            continue
        if mood == "happy":
            cy -= round(3*abs(math.sin(phase)))
            draw.arc((cx-21,cy-11,cx+21,cy+28), 183, 357, fill=1, width=7)
            continue
        blink = (i==15 and mood in ("idle","focus","thinking"))
        if blink:
            draw.rounded_rectangle((cx-17,cy-2,cx+17,cy+2),2,fill=1)
            continue
        rx, ry = 18, 21
        gaze_x, gaze_y = round(4*math.sin(phase)), 0
        if mood == "curious":
            ry = 25 if side else 13
            cy += 4 if side else -4
            gaze_x = 5
            gaze_y = round(3*math.sin(phase))
        elif mood == "focus":
            rx, ry, gaze_x = 21, 10, 2-4*side
        elif mood == "typing":
            ry = 12
            cy += round(4*math.sin(phase*2+side*math.pi))
            gaze_y = 3
        elif mood == "listening":
            ry = 24+round(2*math.sin(phase))
            gaze_x = -3
        elif mood == "thinking":
            cy -= 3
            gaze_x, gaze_y = 5+round(2*math.sin(phase)), -8
        elif mood == "speaking":
            ry = 16+round(5*math.sin(phase*2))
            cy -= round(2*math.sin(phase*2))
        draw.rounded_rectangle((cx-rx,cy-ry,cx+rx,cy+ry), min(ry,rx,14), fill=1)
        px, py = cx+gaze_x, cy+gaze_y
        r = 6 if mood in ("focus","typing") else 8
        draw.ellipse((px-r,py-r,px+r,py+r), fill=0)
        draw.ellipse((px-3,py-4,px-1,py-2), fill=1)
    return image


def build():
    # Each directory record names a mood and gives its frame period in milliseconds.
    directory = b"".join(struct.pack("<12sH2x",name.encode(),ms) for name,ms in MOODS.items())
    pictures = b"".join(frame(name,i).tobytes().translate(LSB) for name in MOODS for i in range(FRAMES))
    return struct.pack("<4sBBBB",b"EYE1",W,H,FRAMES,len(MOODS))+directory+pictures


if __name__ == "__main__":
    folder = Path(__file__).parent
    (folder/"eyes.bin").write_bytes(build())
    samples, periods = [], []
    for mood in MOODS:
        for i in range(FRAMES):
            display = Image.new("P", (240,135), 0)
            display.putpalette([15,24,36,180,242,201] + [0]*762)
            display.paste(1, (40,27,200,107), frame(mood,i))
            samples.append(display)
            periods.append(MOODS[mood])
    samples[0].save(folder/"eyes-preview.gif", save_all=True, append_images=samples[1:],
                    duration=periods, loop=0, optimize=False)
