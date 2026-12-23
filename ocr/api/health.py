from fastapi import APIRouter, Request

from ..config import MODEL, DEVICE

router = APIRouter()


@router.get("/health")
def health(request: Request):
    return {"model": MODEL, "backend": "paddleocr", "device": DEVICE, "status": "ready"}


@router.get("/metrics")
def metrics(request: Request):
    return {"model": MODEL, "backend": "paddleocr", "device": DEVICE, **request.app.state.engine.metrics.snapshot()}
