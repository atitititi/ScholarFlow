from types import SimpleNamespace
import threading

import pytest
from PIL import Image

from ..inference.pp_structure import Engine


def test_predictor_thread_and_bgr():
    class Page(dict):
        markdown = {"markdown_texts": "page"}

    def load():
        owner = threading.get_ident()

        def predict(input):
            assert threading.get_ident() == owner
            assert input[0, 0].tolist() == [3, 2, 1]
            return [Page(parsing_res_list=[
                SimpleNamespace(label="table", content="a"),
                SimpleNamespace(label="table", content="b"),
                SimpleNamespace(label="display_formula", content="x"),
            ])]
        return SimpleNamespace(predict=predict)

    engine = Engine(load)
    try:
        with engine.session() as predict:
            result = predict(Image.new("RGB", (1, 1), (1, 2, 3)))
            assert result == {"markdown": "page", "tables": ["a", "b"], "formulas": ["x"]}
    finally:
        engine.close()


def test_failure_releases_lock():
    engine = Engine(lambda: None)
    try:
        with pytest.raises(RuntimeError):
            with engine.session():
                raise RuntimeError("failure")
        assert engine.metrics.snapshot()["status"] == "failed"
        with engine.session():
            pass
    finally:
        engine.close()
