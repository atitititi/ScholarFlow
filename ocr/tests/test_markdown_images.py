import re

from PIL import Image

from ..markdown_images import embed_images, save_markdown


def test_same_coordinates_on_different_pages(tmp_path):
    pages = []
    for color in ("red", "blue"):
        pages.append(embed_images({
            "markdown_texts": '<img src="imgs/box.jpg"> ![](imgs/box.jpg)',
            "markdown_images": {"imgs/box.jpg": Image.new("RGB", (3, 2), color)},
        }))
    assert all("imgs/" not in page and page.count("data:image/png;base64,") == 2 for page in pages)
    target = tmp_path / "paper.md"
    save_markdown(target, "\n".join(pages))
    paths = re.findall('src="(.*?)"', target.read_text())
    assert len(set(paths)) == 2
    for name, pixel in zip(paths, [(255, 0, 0), (0, 0, 255)]):
        with Image.open(tmp_path / name) as img:
            assert img.getpixel((0, 0)) == pixel
