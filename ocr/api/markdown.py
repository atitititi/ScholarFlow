import re
from pathlib import PureWindowsPath
from urllib.parse import quote

from fastapi.responses import PlainTextResponse


class MarkdownResponse(PlainTextResponse):
    media_type = "text/markdown"


def download(filename, text):
    stem = PureWindowsPath(filename or "ocr").stem.strip(". ") or "ocr"
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem) + ".md"
    fallback = name if name.isascii() else "ocr.md"
    disposition = f"""attachment; filename="{fallback}"; filename*=UTF-8''{quote(name, safe="")}"""
    return MarkdownResponse(text.rstrip() + "\n", headers={"Content-Disposition": disposition})
