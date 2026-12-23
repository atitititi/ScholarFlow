import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from time import perf_counter

from .. import config
from ..markdown_images import embed_images
from ..core.exceptions import OCRError
from ..core.metrics import Metrics


def load_pipeline():
    from paddleocr import PPStructureV3

    return PPStructureV3(
        device=config.DEVICE,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        use_table_recognition=True,
        use_formula_recognition=True,
    )


class Engine:
    def __init__(self, loader=load_pipeline):
        self.metrics = Metrics()
        self.lock = threading.Lock()
        # Keep construction and prediction on the same thread for Paddle predictors.
        self.worker = ThreadPoolExecutor(max_workers=1)
        try:
            self.pipeline = self.worker.submit(loader).result()
        except Exception:
            self.close()
            raise

    def close(self):
        self.worker.shutdown(wait=True)

    @contextmanager
    def session(self):
        if not self.lock.acquire(blocking=False):
            raise OCRError(503, "OCR busy. Retry later.")
        try:
            self.metrics.start()
            yield self.predict
        except Exception:
            self.metrics.finish("failed")
            raise
        else:
            self.metrics.finish("done")
        finally:
            self.lock.release()

    def predict(self, image):
        self.metrics.stage("inference", width=image.width, height=image.height)
        start = perf_counter()
        result = self.worker.submit(self._predict, image).result()
        self.metrics.stage("parsed", inference_s=round(perf_counter() - start, 4),
                           tables=len(result["tables"]), formulas=len(result["formulas"]))
        return result

    def _predict(self, image):
        import numpy as np

        bgr = np.asarray(image)[:, :, ::-1].copy()
        page, = self.pipeline.predict(input=bgr)
        blocks = page["parsing_res_list"]
        tables = [b.content for b in blocks if b.label == "table" and b.content]
        formulas = [b.content for b in blocks if b.label in
                    ("formula", "display_formula", "inline_formula") and b.content]
        return dict(markdown=embed_images(page.markdown), tables=tables, formulas=formulas)
