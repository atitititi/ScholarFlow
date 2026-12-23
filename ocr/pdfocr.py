import argparse
import os
from pathlib import Path
from urllib.parse import quote

import httpx

if __package__:
    from .markdown_images import save_markdown
else:
    from markdown_images import save_markdown

root = Path(__file__).resolve().parents[1]
sample = root / "data/samples/Training Documents Reranker with Search Rubrics for Deep Research Agent.pdf"
parser = argparse.ArgumentParser(description="Download a PDF as Markdown")
parser.add_argument("pdf", nargs="?", type=Path, default=sample)
parser.add_argument("--start", type=int, default=1)
parser.add_argument("--end", type=int)
parser.add_argument("-o", "--output", type=Path)
args = parser.parse_args()
port = int(os.getenv("OCR_PORT", os.getenv("GLM_OCR_PORT", "8081")))
params = {"start_page": args.start}
if args.end is not None:
    params["end_page"] = args.end
target = args.output or root / "output_ppstructure" / (args.pdf.stem + ".md")
if target.suffix.lower() != ".md":
    parser.error("Output must be a .md file")
with args.pdf.open("rb") as f:
    response = httpx.post(
        f"http://127.0.0.1:{port}/ocr/pdf", timeout=None, trust_env=False,
        files={"file": f}, params=params,
    )
response.raise_for_status()
if not response.headers["content-type"].startswith("text/markdown"):
    raise RuntimeError("Expected Markdown. Check the OCR service version.")
text = response.content.decode("utf-8")
try:
    relative = os.path.relpath(args.pdf.resolve(), target.parent.resolve())
    source = quote(Path(relative).as_posix(), safe="/")
except ValueError:  # Different Windows drives
    source = args.pdf.resolve().as_uri()
text = text.replace(f"](./{quote(args.pdf.name, safe='')}#page=", f"]({source}#page=")
save_markdown(target, text)
print(target.resolve())
