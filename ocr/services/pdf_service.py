import logging
from time import perf_counter

import pymupdf
from PIL import Image

from ..config import PDF_LIMIT
from ..core.exceptions import OCRError
from ..schemas.ocr import Page, PDFResult
from .ocr_service import recognize_page
from .superscripts import restore_superscripts


def recognize_pdf(engine, raw, start_page, end_page, dpi, task):
    if len(raw) > PDF_LIMIT:
        raise OCRError(413, "Maximum PDF size is 50 MiB")
    if b"%PDF-" not in raw[:1024]:
        raise OCRError(400, "Expected PDF")
    with engine.session() as predict:
        try:
            doc = pymupdf.open(stream=raw, filetype="pdf")
        except (ValueError, RuntimeError) as exc:
            raise OCRError(400, "Invalid PDF") from exc
        with doc:
            if doc.needs_pass:
                raise OCRError(400, "Unlock the PDF first")
            last = end_page or len(doc)
            if not start_page <= last <= len(doc):
                raise OCRError(422, f"Invalid page range for {len(doc)} pages")
            pages = []
            for number in range(start_page, last + 1):
                engine.metrics.page(number, last, "render")
                start = perf_counter()
                try:
                    page = doc[number - 1]
                    image = render(page, dpi)
                except (ValueError, RuntimeError) as exc:
                    raise OCRError(400, f"Invalid page {number}") from exc
                engine.metrics.stage("inference", render_s=round(perf_counter() - start, 4),
                                     width=image.width, height=image.height)
                with image:
                    result = recognize_page(predict, image, task)
                if task == "text":
                    try:
                        result.text = restore_superscripts(page, result.text)
                    except (RuntimeError, ValueError) as exc:
                        logging.getLogger(__name__).warning("Page %s text layer unavailable: %s", number, exc)
                engine.metrics.record()
                pages.append(Page(page=number, **result.model_dump()))
            return PDFResult(total_pages=len(doc), pages=pages)


def render(page, dpi):
    rect = page.rect
    if rect.is_empty or rect.is_infinite:
        raise ValueError("Invalid page dimensions")
    scale = min(dpi / 72, 3508 / max(rect.width, rect.height))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                          colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
