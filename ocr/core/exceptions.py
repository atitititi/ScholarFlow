import logging

from fastapi.responses import JSONResponse


class OCRError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


async def handle_error(request, exc):
    if isinstance(exc, OCRError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)
    logging.getLogger(__name__).exception("OCR failed on %s", request.url.path)
    return JSONResponse({"detail": "Internal OCR error"}, status_code=500)
