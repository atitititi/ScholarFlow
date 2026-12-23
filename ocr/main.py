if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "ocr"

from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import config
from .api import health, ocr, pdf, table
from .core.exceptions import OCRError, handle_error
from .core.logging import configure_logging
from .inference.pp_structure import Engine


def create_app(loader=Engine):
    @asynccontextmanager
    async def lifespan(app):
        configure_logging()
        app.state.engine = loader()
        try:
            yield
        finally:
            app.state.engine.close()

    app = FastAPI(title="ScholarFlow OCR", lifespan=lifespan)
    app.add_exception_handler(OCRError, handle_error)
    app.add_exception_handler(Exception, handle_error)
    for module in (health, ocr, pdf, table):
        app.include_router(module.router)
    return app


app = create_app()


def run():
    import uvicorn
    uvicorn.run(app, host=config.HOST, port=config.PORT)


if __name__ == "__main__":
    run()
