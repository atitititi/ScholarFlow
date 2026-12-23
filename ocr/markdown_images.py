import base64
import hashlib
import io
import re
from pathlib import Path

from PIL import Image


def embed_images(markdown):
    """Resolve each page before joining pages with potentially identical paths."""
    text = markdown["markdown_texts"]
    for path, image in markdown.get("markdown_images", {}).items():
        path = str(path)
        if path not in text:
            continue
        if not isinstance(image, Image.Image):
            image = Image.fromarray(image)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        text = text.replace(path, uri)
    return text


def save_markdown(target: Path, text: str):
    """Save embedded figures with content-based names independent of server paths."""
    target.parent.mkdir(parents=True, exist_ok=True)

    def extract(match):
        data = base64.b64decode(match[1], validate=True)
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid embedded PNG")
        name = hashlib.sha256(data).hexdigest()[:24] + ".png"
        path = target.parent / "imgs" / name
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            path.write_bytes(data)
        return "imgs/" + name

    text = re.sub(r"data:image/png;base64,([A-Za-z0-9+/]+=*)", extract, text)
    target.write_text(text, encoding="utf-8")
