"""Recover numeric superscripts flattened by raster OCR."""
import re

import pymupdf


_PROTECTED = re.compile(
    r"<table\b.*?</table>|<[^>]*>|\$\$.*?\$\$|\$[^$\n]+\$|"
    r"```.*?```|`[^`\n]*`|https?://\S+|\]\([^)]*\)",
    re.IGNORECASE | re.DOTALL,
)


def restore_superscripts(page, markdown):
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    blocks = page.get_text("dict", flags=flags)["blocks"]
    visible = _PROTECTED.sub(lambda m: "\0" * len(m[0]), markdown)
    edits = {}
    for block in blocks:
        for line in block.get("lines", []):
            spans = line["spans"]
            for i, span in enumerate(spans):
                if not i or not span["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT:
                    continue
                number = span["text"].strip()
                if not re.fullmatch(r"[0-9]{1,3}", number):
                    continue
                # Prefer longer context, falling back to a unique preceding word.
                words = "".join(s["text"] for s in spans[:i]).split()[-3:]
                while words:
                    anchor = r"[ \t]+".join(map(re.escape, words))
                    if len("".join(words)) < 4:
                        break
                    pattern = rf"(?<!\w){anchor}[ \t]*({number})(?!\w|[.]\d)"
                    matches = list(re.finditer(pattern, visible))
                    if len(matches) == 1:
                        edits[matches[0].span(1)] = number
                        break
                    words.pop(0)
    for (start, end), number in sorted(edits.items(), reverse=True):
        markdown = markdown[:start] + f"<sup>{number}</sup>" + markdown[end:]
    return markdown
