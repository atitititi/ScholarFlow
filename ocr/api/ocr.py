import time
import uuid

from fastapi import APIRouter, Query, Request, UploadFile

from ..config import LIMIT
from ..schemas.ocr import Chat, Task
from ..services.ocr_service import recognize, recognize_chat

from .markdown import MarkdownResponse, download

router = APIRouter()


@router.post("/ocr", response_class=MarkdownResponse)
def ocr(request: Request, file: UploadFile, task: Task = "text",
        max_tokens: int = Query(1024, ge=1, le=4096, deprecated=True)) -> MarkdownResponse:
    result = recognize(request.app.state.engine, file.file.read(LIMIT + 1), task)
    return download(file.filename, result.text)


@router.post("/v1/chat/completions")
def chat(request: Request, req: Chat):
    result = recognize_chat(request.app.state.engine, req)
    return {"id": "chatcmpl-" + uuid.uuid4().hex, "object": "chat.completion",
            "created": int(time.time()), "model": "PP-StructureV3",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": result.text},
                         "finish_reason": "length" if result.reached_token_limit else "stop"}]}
