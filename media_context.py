"""Index an explicitly selected save with local vision or public page metadata."""

from contextlib import contextmanager
from html.parser import HTMLParser
from io import BytesIO
import http.client
import ipaddress
import socket
import ssl
import subprocess
from urllib.parse import urljoin, urlsplit


class PageSummary(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = []
        self.meta = {}
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            item = dict(attrs)
            field = item.get("property") or item.get("name") or ""
            if field.lower() in ("og:title", "og:description", "description"):
                self.meta[field.lower()] = (item.get("content") or "").strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.title.append(text)


@contextmanager
def public_response(address, *, accept, https_only=False):
    for _ in range(5):
        url = urlsplit(address)
        if (
            url.scheme not in (("https",) if https_only else ("https", "http"))
            or not url.hostname
            or url.username
            or url.password
            or url.port not in (None, 80, 443)
        ):
            raise ValueError("Choose a public web link.")
        port = url.port or (443 if url.scheme == "https" else 80)
        ips = [
            entry[4][0]
            for entry in socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM)
        ]
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError("Only public page previews can be indexed.")
        conn = http.client.HTTPConnection(url.hostname, port, timeout=12)
        try:
            conn.sock = socket.create_connection((ips[0], port), timeout=12)
            if url.scheme == "https":
                conn.sock = ssl.create_default_context().wrap_socket(
                    conn.sock, server_hostname=url.hostname
                )
            conn.request(
                "GET",
                (url.path or "/") + ("?" + url.query if url.query else ""),
                headers={
                    "User-Agent": "Pip desktop link preview",
                    "Accept": accept,
                },
            )
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    address = urljoin(address, response.getheader("Location") or "")
                    continue
                if response.status != 200:
                    # A busy host can recover. Other statuses describe the content itself.
                    retry = response.status == 429 or response.status >= 500
                    raise (OSError if retry else ValueError)(
                        "The remote service could not supply the requested content."
                    )
                yield response
                return
        finally:
            conn.close()
    raise ValueError("Too many page redirects.")


def public_summary(address):
    with public_response(address, accept="text/html") as response:
        if "text/html" not in (
            response.getheader("Content-Type") or ""
        ):
            raise ValueError(
                "This site does not offer a public page preview. Add a note or share the video file."
            )
        parser = PageSummary()
        parser.feed(response.read(400000).decode("utf-8", "replace"))
        summary = "\n".join(
            filter(
                None,
                (
                    parser.meta.get("og:title")
                    or "".join(parser.title).strip(),
                    parser.meta.get("og:description")
                    or parser.meta.get("description"),
                ),
            )
        )
        if not summary:
            raise ValueError(
                "No public description. Add your own note or share the file."
            )
        return summary[:1800]


def visual(path, video):
    from PIL import Image, ImageOps

    if not video:
        with Image.open(path) as original:
            return ImageOps.exif_transpose(original).convert("RGB")
    import imageio_ffmpeg as ffmpeg

    reader = ffmpeg.read_frames(
        str(path),
        pix_fmt="rgb24",
        input_params=["-protocol_whitelist", "file,pipe"],
        output_params=[
            "-frames:v",
            "3",
            "-vf",
            "fps=1/3:start_time=0,scale=400:300:force_original_aspect_ratio=decrease,pad=400:300:(ow-iw)/2:(oh-ih)/2",
        ],
    )
    frames = []
    try:
        next(reader)
        for raw in reader:
            frames.append(Image.frombytes("RGB", (400, 300), raw))
    finally:
        reader.close()
    if not frames:
        # High frame intervals can omit a very short clip.
        proc = subprocess.run(
            [
                ffmpeg.get_ffmpeg_exe(),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=400:-2",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "pipe:1",
            ],
            capture_output=True,
            timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not proc.stdout:
            raise ValueError("No video frame could be read.")
        return Image.open(BytesIO(proc.stdout)).convert("RGB")
    sheet = Image.new("RGB", (400 * len(frames), 300))
    for i, frame in enumerate(frames):
        sheet.paste(frame, (400 * i, 0))
    return sheet


def analyze(library, item):
    from brain import stream_reply

    kind = item["kind"]
    if kind == "Link":
        text = public_summary(item["source"])
    elif kind in ("Image", "Video"):
        image = visual(library.media / item["source"], kind == "Video")
        instruction = (
            "Describe the visible sampled video frames in one brief factual sentence."
            if kind == "Video"
            else "Describe the visible picture in one brief factual sentence for later search."
        )
        text = stream_reply(instruction, image=image, max_tokens=112)
    else:
        return item["source"]
    with library.connection() as db:
        db.execute("UPDATE saves SET analysis=? WHERE id=?", (text, item["id"]))
        db.execute("DELETE FROM media_queue WHERE id=?", (item["id"],))
    return text
