import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import tiktoken

from experiments.retrieval.chunker import load_markdown, split_by_heading, split_into_chunks


class TestChunker(unittest.TestCase):
    def chunks(self, text):
        chunks = split_into_chunks(split_by_heading(text))
        self.assertEqual(text, "".join(
            c["raw_heading"] + c["prefix"] + c["content"] + c["suffix"] for c in chunks
        ))
        return chunks

    def test_file(self):
        text = "前言\r\n# 第一章\r\n正文\r\n \r\n下一段\r\n## 空章"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.md"
            path.write_bytes(text.encode())
            chunks = self.chunks(load_markdown(str(path)))
        self.assertEqual([c["heading"] for c in chunks], ["", "第一章", "第一章", "空章"])

    def test_table(self):
        table = "<TABLE id='a'>\n\n# cell\n<table>" + "文本" * 800 + "</table></TABLE>"
        chunks = self.chunks("# H\n前" + table + "\n\n后")
        self.assertEqual([c["type"] for c in chunks], ["text", "table", "text"])
        self.assertEqual(chunks[1]["content"], table)

        self.assertEqual(self.chunks(table + "\n\n")[0]["content"], table)

    def test_unicode(self):
        chunks = self.chunks("中🙂abc<|endoftext|>" * 400)
        enc = tiktoken.get_encoding("cl100k_base")
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(enc.encode_ordinary(chunk["content"])), 512)

    def test_fence(self):
        chunks = self.chunks("# A\n```md\n# B\n<table>\n```\n## C\n正文")
        self.assertEqual([c["heading"] for c in chunks], ["A", "C"])
        self.assertEqual(self.chunks(""), [])

    def test_page_markers(self):
        def marker(n):
            return (f'<a id="pdf-page-{n}"></a>\r\n\r\n'
                    f'[PDF 第 {n} 页 / 共 28 页](../paper.pdf#page={n})\r\n\r\n')

        chunks = self.chunks(marker(1) + "# A\n正文\n\n" + marker(2)
                             + "<table>表</table>\n## B\n结尾")
        self.assertEqual([c["page"] for c in chunks], [1, 2, 2])
        self.assertEqual([c["content"].strip() for c in chunks],
                         ["正文", "<table>表</table>", "结尾"])
        self.assertIsNone(self.chunks("前言")[0]["page"])

    def test_wrapped_table(self):
        from experiments.retrieval.chunker import retrieval_text

        opening = '<div style="text-align: center;"><html><body>'
        data = "<table><tr><td>17.6</td></tr></table>"
        closing = "</body></html></div>\n\n"
        caption = "<div>Table 2: Exact Match (EM)</div>\n\n"
        image = '<div><img src="paper.png"/></div>\n\n'
        chunks = self.chunks("# Results\n" + opening + data + closing + caption + image + "Figure 1: Test")
        self.assertEqual(len(chunks), 2)
        table, figure = chunks
        self.assertEqual(table["content"], data)
        self.assertEqual(table["prefix"], opening)
        self.assertEqual(table["suffix"], closing + caption)
        self.assertEqual(table["caption"], "Table 2: Exact Match (EM)")
        self.assertEqual(figure["prefix"], image)
        self.assertEqual(retrieval_text(table), "Results\nTable 2: Exact Match (EM)\n" + data)

    def test_inline_page(self):
        text = '上页<a id="pdf-page-3"></a>[PDF 第 3 页 / 共 28 页](paper.pdf#page=3)下页'
        chunks = self.chunks(text)
        self.assertEqual([(c["page"], c["content"]) for c in chunks],
                         [(None, "上页"), (3, "下页")])
