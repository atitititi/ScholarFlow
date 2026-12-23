import base64
import io

import pymupdf
import pytest
from types import SimpleNamespace
from fastapi.testclient import TestClient
from PIL import Image

from ..inference.pp_structure import Engine
from ..main import create_app


@pytest.fixture
def client():
    class Prediction(dict):
        markdown = {"markdown_texts": "Text"}

    def predict(input):
        assert input.shape[2] == 3
        return [Prediction(parsing_res_list=[
            SimpleNamespace(label="table", content="Table"),
            SimpleNamespace(label="formula", content="Formula"),
        ])]

    with TestClient(create_app(lambda: Engine(lambda: SimpleNamespace(predict=predict)))) as api:
        yield api


@pytest.fixture
def png():
    buf = io.BytesIO()
    Image.new("L", (32, 32)).save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("path,task", [
    ("/ocr", "Text"), ("/ocr?task=formula", "Formula"),
    ("/ocr?task=table", "Table"), ("/ocr/table", "Table"),
])
def test_image(client, png, path, task):
    response = client.post(path, files={"file": png})
    assert response.text == task + "\n"
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert "attachment;" in response.headers["content-disposition"]


def test_filename(client, png):
    r = client.post("/ocr", files={"file": ("\u8bba\u6587.png", png)})
    assert "filename*=UTF-8''%E8%AE%BA%E6%96%87.md" in r.headers["content-disposition"]


def test_chat(client, png):
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    parts = [{"type": "image_url", "image_url": {"url": url}},
             {"type": "text", "text": "Formula Recognition:"}]
    body = {"model": "glm-ocr", "max_tokens": 1,
            "messages": [{"role": "user", "content": parts}]}
    choice = client.post("/v1/chat/completions", json=body).json()["choices"][0]
    assert choice["message"]["content"] == "Formula"
    assert choice["finish_reason"] == "stop"


def test_pdf(client):
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page()
        files = {"file": ("paper #1.pdf", doc.tobytes())}
    response = client.post("/ocr/pdf?task=table&start_page=2", files=files)
    assert response.text.startswith('<a id="pdf-page-2"></a>')
    assert "[PDF \u7b2c 2 \u9875 / \u5171 2 \u9875](./paper%20%231.pdf#page=2)" in response.text
    assert response.text.endswith("Table\n")
    assert "pdf-page-1" not in response.text
    assert client.post("/ocr/pdf?start_page=3", files=files).status_code == 422
    text = client.post("/ocr/pdf", files=files).text
    assert text.count("Text") == 2
    assert text.index("#page=1") < text.index("Text") < text.index("#page=2") < text.rindex("Text")
    assert text.count('id="pdf-page-') == 2


def test_errors(client, png):
    assert client.get("/health").json()["backend"] == "paddleocr"
    for path in ["/ocr", "/ocr/pdf", "/ocr/table"]:
        assert client.post(path, files={"file": b"bad"}).status_code == 400
    assert client.post("/ocr?max_tokens=0", files={"file": png}).status_code == 422
    with client.app.state.engine.session():
        assert client.post("/ocr/table", files={"file": png}).status_code == 503


def test_live_metrics(client, png):
    assert client.get("/metrics").json()["status"] == "idle"
    engine = client.app.state.engine
    with engine.session():
        engine.metrics.page(3, 6, "render")
        live = client.get("/metrics").json()
        assert live["current_page"] == 3 and live["status"] == "running"
        assert live["stage"] == "render"
    client.post("/ocr", files={"file": b"bad"})
    assert client.get("/metrics").json()["status"] == "failed"
    client.post("/ocr", files={"file": png})
    done = client.get("/metrics").json()
    assert done["status"] == "done" and done["completed"] == 1
    assert done["avg_page_s"] == done["pages"][0]["page_s"]
    assert done["tables"] == done["formulas"] == 1 and "inference_s" in done["pages"][0]
