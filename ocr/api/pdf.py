from pathlib import PureWindowsPath
from urllib.parse import quote

from fastapi import APIRouter, Query, Request, UploadFile

from ..config import PDF_LIMIT
from ..schemas.ocr import Task
from ..services.pdf_service import recognize_pdf

from .markdown import MarkdownResponse, download

router = APIRouter()


@router.post("/ocr/pdf", response_class=MarkdownResponse)
def pdf_ocr(request: Request, file: UploadFile, start_page: int = Query(1, ge=1),
            end_page: int | None = Query(None, ge=1),
            dpi: int = Query(200, ge=72, le=250),
            max_tokens: int = Query(2048, ge=1, le=4096, deprecated=True),
            task: Task = "text") -> MarkdownResponse:
    result = recognize_pdf(request.app.state.engine, file.file.read(PDF_LIMIT + 1),
                         start_page, end_page, dpi, task)
    source = quote(PureWindowsPath(file.filename or "source.pdf").name, safe="")
    sections = []
    for page in result.pages:
        marker = f'<a id="pdf-page-{page.page}"></a>'
        link = f"[PDF 第 {page.page} 页 / 共 {result.total_pages} 页](./{source}#page={page.page})"
        sections.append(f"{marker}\n\n{link}\n\n{page.text.strip()}".rstrip())
    return download(file.filename, "\n\n".join(sections))
