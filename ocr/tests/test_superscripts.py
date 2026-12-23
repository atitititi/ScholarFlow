import pymupdf

from ..services.superscripts import restore_superscripts


def test_numeric_superscripts():
    with pymupdf.open() as doc:
        page = doc.new_page()
        for y, name, number in [(80, "BGE-Reranker-Large", "4"), (100, "v1.5", "5")]:
            page.insert_text((50, y), name, fontsize=11)
            x = 50 + pymupdf.get_text_length(name, fontsize=11)
            page.insert_text((x, y - 4), number, fontsize=8)
        original = "BGE-Reranker-Large4, MonoT5 v1.55"
        expected = "BGE-Reranker-Large<sup>4</sup>, MonoT5 v1.5<sup>5</sup>"
        assert restore_superscripts(page, original) == expected
        assert restore_superscripts(page, expected) == expected
        for text in ("v1.55 v1.55", "v1.550", "v1.5", "$v1.55$", "https://host/v1.55",
                     "<table><td>v1.55</td></table>", "BGE-Reranker-Large40"):
            assert restore_superscripts(page, text) == text


def test_no_text_layer():
    with pymupdf.open() as doc:
        assert restore_superscripts(doc.new_page(), "Model4") == "Model4"
