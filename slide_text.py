"""Read bounded DrawingML text locally without starting Office or resolving external relationships."""

from pathlib import Path
import re
from xml.parsers import expat
import zipfile

PRESENTATIONS = {".ppt", ".pptx"}
DRAWING = {
    "http://schemas.openxmlformats.org/drawingml/2006/main t",
    "http://purl.oclc.org/ooxml/drawingml/main t",
}


def slide_text(path: Path, extension: str) -> str:
    with path.open("rb") as src:
        header = src.read(8)
    if extension == ".ppt":
        if header != bytes.fromhex("d0cf11e0a1b11ae1"):
            raise ValueError("Invalid binary PowerPoint file.")
        return ""
    if not header.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid PowerPoint package.")

    def reject_doctype(*_):
        raise ValueError("PowerPoint slide contains an unsupported document type.")

    try:
        with zipfile.ZipFile(path) as deck:
            if "ppt/presentation.xml" not in deck.namelist():
                raise ValueError("This package has no PowerPoint presentation.")
            slides = []
            for part in deck.infolist():
                match = re.fullmatch(
                    r"ppt/slides/slide([1-9][0-9]{0,6})\.xml", part.filename
                )
                if match:
                    slides.append((int(match[1]), part))
            # Keep the original even when extraction exceeds the local processing budget.
            if len(slides) > 1000 or sum(p.file_size for _, p in slides) > 12 * 1024**2:
                return ""
            output, remaining = [], 64000
            for _, part in sorted(slides, key=lambda pair: pair[0]):
                if not remaining:
                    break
                chunks = []
                active = False

                def start(tag, _attrs):
                    nonlocal active
                    active = tag in DRAWING

                def end(tag):
                    nonlocal active
                    if tag in DRAWING:
                        chunks.append(" ")
                    active = False

                def characters(value):
                    nonlocal remaining
                    if active and remaining:
                        clipped = value[:remaining]
                        chunks.append(clipped)
                        remaining -= len(clipped)

                parser = expat.ParserCreate(namespace_separator=" ")
                parser.StartElementHandler = start
                parser.EndElementHandler = end
                parser.CharacterDataHandler = characters
                parser.StartDoctypeDeclHandler = reject_doctype
                with deck.open(part) as stream:
                    parser.ParseFile(stream)
                output.append(" ".join("".join(chunks).split()))
            return "\n".join(filter(None, output))
    except (
        zipfile.BadZipFile,
        expat.ExpatError,
        RuntimeError,
        NotImplementedError,
    ) as exc:
        raise ValueError("Could not read the PowerPoint package.") from exc
