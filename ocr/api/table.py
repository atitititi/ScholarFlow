from fastapi import APIRouter, Query, Request, UploadFile

from ..config import LIMIT
from ..services.ocr_service import recognize

from .markdown import MarkdownResponse, download

router = APIRouter()


@router.post("/ocr/table", response_class=MarkdownResponse)
def table(request: Request, file: UploadFile,
          max_tokens: int = Query(2048, ge=1, le=4096, deprecated=True)) -> MarkdownResponse:
    result = recognize(request.app.state.engine, file.file.read(LIMIT + 1), "table")
    return download(file.filename, result.text)
