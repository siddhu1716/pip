"""AppKit and Quartz counterparts for the shared desktop companion."""
import math
import os
from pathlib import Path
import time
from types import SimpleNamespace

from AppKit import NSEvent, NSScreen, NSWorkspace
import Quartz


def work_area(x, y):
    screens = NSScreen.screens()
    top = screens[0].frame().size.height
    screen = next((s for s in screens if Quartz.CGRectContainsPoint(s.frame(), (x, top-y))), screens[0])
    rect = screen.visibleFrame()
    return SimpleNamespace(left=int(rect.origin.x), top=int(top - rect.origin.y - rect.size.height),
                           right=int(rect.origin.x + rect.size.width), bottom=int(top - rect.origin.y))


def mouse_state(_):
    return 0x8000 if NSEvent.pressedMouseButtons() & 1 else 0


class TypingPulse:
    """Read only the elapsed time since a keypress, never its key or characters."""
    def __init__(self):
        self.previous = self.burst_until = -math.inf

    @property
    def last(self):
        timestamp = time.monotonic() - Quartz.CGEventSourceSecondsSinceLastEventType(
            Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGEventKeyDown)
        if timestamp - self.previous > 0.04:
            if timestamp - self.previous < 0.30:
                self.burst_until = timestamp + 0.5
            self.previous = timestamp
        return self.previous

    def close(self):
        pass


def windows():
    flags = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    return [w for w in Quartz.CGWindowListCopyWindowInfo(flags, 0) or []
            if w.get("kCGWindowLayer") == 0 and w.get("kCGWindowOwnerPID") != os.getpid()]


def front_id():
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is not None:
        return next((w["kCGWindowNumber"] for w in windows() if w.get("kCGWindowOwnerPID") == app.processIdentifier()), None)


def window_name(window, title):
    name = window.get("kCGWindowOwnerName", "")
    text = window.get("kCGWindowName", "") if title else ""
    return name + (" · " + text if text else "")


def window_context(ident, title):
    return next((window_name(w, title) for w in windows() if w["kCGWindowNumber"] == ident), "")


def capture(mode, path):
    if mode == "Clipboard":
        from PIL import Image, ImageGrab
        image = ImageGrab.grabclipboard()
        if not isinstance(image, Image.Image):
            raise ValueError("Copy a screenshot or link first.")
        image.save(path, "PNG")
        return ""
    from Foundation import NSURL
    import Vision
    request = Vision.VNRecognizeTextRequest.alloc().init()
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
        NSURL.fileURLWithPath_(str(Path(path).resolve())), {})
    success, error = handler.performRequests_error_([request], None)
    if not success:
        raise ValueError(str(error.localizedDescription()) if error else "Could not read image text.")
    return "\n".join(str(candidates[0].string()) for result in request.results() or []
                     if (candidates := result.topCandidates_(1)))


def snapshot(kind, ident):
    from io import BytesIO
    import subprocess
    from PIL import Image
    helper = Path(__file__).with_name("capture")
    if not helper.is_file():
        raise OSError("Use the built Pip.app for native screen capture.")
    result = subprocess.run([str(helper), kind, str(ident)], capture_output=True, timeout=60)
    if result.returncode == 3:
        raise OSError("Allow Pip to record the screen in System Settings, then reopen Pip.")
    if result.returncode:
        raise OSError("The window or display is no longer available.")
    with Image.open(BytesIO(result.stdout)) as image:
        return image.convert("RGB")


def screen_frame():
    from PIL import Image
    displays = [s.deviceDescription()["NSScreenNumber"] for s in NSScreen.screens()]
    frames = [(display, Quartz.CGDisplayBounds(display)) for display in displays]
    left = int(min(rect.origin.x for _, rect in frames))
    top = int(min(rect.origin.y for _, rect in frames))
    right = int(max(rect.origin.x + rect.size.width for _, rect in frames))
    bottom = int(max(rect.origin.y + rect.size.height for _, rect in frames))
    image = Image.new("RGB", (right-left, bottom-top))
    for display, rect in frames:
        frame = snapshot("display", display)
        size = int(rect.size.width), int(rect.size.height)
        if frame.size != size:
            frame = frame.resize(size)
        image.paste(frame, (int(rect.origin.x)-left, int(rect.origin.y)-top))
    return image, left, top
