import base64
import binascii
import io

from PIL import Image, ImageOps

from ..config import LIMIT
from ..core.exceptions import OCRError
from ..schemas.ocr import Chat, Result



def recognize_page(predict, image, task):
    data = predict(image)
    text = data["markdown"] if task == "text" else "\n\n".join(data[task + "s"])
    return Result(text=text, tables=data["tables"], formulas=data["formulas"])


def recognize(engine, data, task):
    if len(data) > LIMIT:
        raise OCRError(413, "Maximum image size is 10 MiB")
    with engine.session() as predict:
        engine.metrics.page(1, 1, "open_image")
        try:
            with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as src:
                if src.width * src.height > 16_000_000:
                    raise OCRError(413, "Maximum 16 megapixels")
                image = ImageOps.exif_transpose(src).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise OCRError(400, "Expected a valid PNG, JPEG or WebP image")
        with image:
            result = recognize_page(predict, image, task)
        engine.metrics.record()
        return result


def recognize_chat(engine, req: Chat):
    try:
        msg, = req.messages
        parts = msg["content"]
        if msg["role"] != "user" or len(parts) != 2:
            raise ValueError
        url, = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
        prompt, = [p["text"] for p in parts if p["type"] == "text"]
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 512:
            raise ValueError
        header, encoded = url.split(",", 1)
        if not header.startswith("data:image/") or not header.endswith(";base64"):
            raise ValueError
        if len(encoded) > 4 * ((LIMIT + 2) // 3):
            raise OCRError(413, "Image too large")
        data = base64.b64decode(encoded, validate=True)
    except (KeyError, TypeError, AttributeError, ValueError, binascii.Error):
        raise OCRError(400, "Send one user message with text and a base64 image_url")
    task = prompt.strip().lower().removesuffix(":").removesuffix(" recognition")
    if task not in ("text", "formula", "table"):
        raise OCRError(422, "Use Text Recognition:, Table Recognition: or Formula Recognition:")
    return recognize(engine, data, task)
