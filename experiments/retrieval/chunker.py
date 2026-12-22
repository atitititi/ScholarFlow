"""Markdown 分块。按序拼接每块的 raw_heading + prefix + content + suffix 可还原全文。"""

import re


# 实验参数，仅限制正文。接入 Embedding 模型后需按其分词器复核完整输入。
_LIMIT = 512
_PAGE_MARKER = re.compile(
    r"""<a\s+id=["']pdf-page-(\d+)["']\s*>\s*</a>"""
    r"|\[PDF\s*第\s*(\d+)\s*页\s*/\s*共\s*\d+\s*页\]\([^\r\n]+#page=\d+\)",
    re.I,
)
_HEADING = re.compile(r"^ {0,3}#{1,6}(?=[ \t\r]|$)([^\n]*)\n?", re.M)
# 顺序扫描，跳过代码围栏内的示例标题和表格。
_BLOCK = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n"
    r".*?(?:^ {0,3}(?P=fence)[`~]*[ \t\r]*$|\Z)"
    r"|(?P<table></?table(?=[\s>])[^>]*>)",
    re.I | re.M | re.S,
)
_BREAK = re.compile(r"(?:\r?\n[ \t]*)+\r?\n")


def load_markdown(file_path: str) -> str:
    """读取 UTF-8 Markdown 文件，保留原始换行符。"""
    with open(file_path, encoding="utf-8", newline="") as source:
        return source.read()


def _protected(text):
    """返回代码围栏和最外层 HTML 表格的范围。"""
    depth = 0
    for match in _BLOCK.finditer(text):
        if match["fence"]:
            if not depth:
                yield match.start(), match.end(), "code"
        elif match["table"].startswith("</"):
            if depth:
                depth -= 1
                if not depth:
                    yield start, match.end(), "table"
        else:
            if not depth:
                start = match.start()
            depth += 1
    if depth:
        yield start, len(text), "table"


def split_by_heading(text: str) -> list[dict]:
    """按一级至六级 # 标题划分章节，前言的 heading 为空字符串。"""
    sections = []
    protected = iter(_protected(text))
    span = next(protected, None)
    start = 0
    heading = raw = ""
    for match in _HEADING.finditer(text):
        while span and span[1] <= match.start():
            span = next(protected, None)
        if span and span[0] <= match.start():
            continue
        if raw or match.start() > start:
            sections.append(dict(heading=heading, raw_heading=raw, content=text[start:match.start()]))
        raw = match.group()
        heading = re.sub(r"[ \t]+#+$", "", match[1].rstrip()).strip()
        start = match.end()
    if raw or start < len(text):
        sections.append(dict(heading=heading, raw_heading=raw, content=text[start:]))
    return sections


def _paragraphs(text):
    start = 0
    for separator in _BREAK.finditer(text):
        if text[start:separator.start()].strip():
            yield text[start:separator.end()]
            start = separator.end()
    if start < len(text):
        yield text[start:]


def _split_long(text):
    import tiktoken

    encoding = tiktoken.get_encoding("cl100k_base")
    tokens = encoding.encode_ordinary(text)
    while len(tokens) > _LIMIT:
        # Token 边界可能落在多字节字符内部，回退到完整字符并复核长度。
        end = _LIMIT
        while True:
            try:
                part = encoding.decode(tokens[:end], errors="strict")
            except UnicodeDecodeError:
                end -= 1
                continue
            if len(encoding.encode_ordinary(part)) <= _LIMIT:
                break
            end -= 1
        yield part
        tokens = tokens[end:]
        if len(tokens) <= _LIMIT:
            tokens = encoding.encode_ordinary(encoding.decode(tokens, errors="strict"))
    if tokens:
        yield encoding.decode(tokens, errors="strict")


_DECORATION = re.compile(r"(?:\s*<(?:/?(?:div|html|body)|img)\b[^>]*>)+\s*", re.I)
_CLOSE = re.compile(r"(?:\s*</(?:div|html|body)\s*>)+\s*", re.I)
_CAPTION = re.compile(r"(?:Table|Figure|表|图)\s*\d+\s*[:：.]", re.I)


def _text_pieces(text):
    # 分页标记两侧可能没有空行，甚至没有换行。
    start = 0
    for marker in _PAGE_MARKER.finditer(text):
        for paragraph in _paragraphs(text[start:marker.start()]):
            yield "text", paragraph
        yield "page", marker.group()
        start = marker.end()
    for paragraph in _paragraphs(text[start:]):
        yield "text", paragraph


def _pieces(text):
    start = 0
    for left, right, kind in _protected(text):
        yield from _text_pieces(text[start:left])
        yield kind, text[left:right]
        start = right
    yield from _text_pieces(text[start:])


def retrieval_text(chunk: dict) -> str:
    """组合检索输入。原始表注已在 suffix 中，回拼原文时无需拼接 caption。"""
    return "\n".join(filter(None, (chunk["heading"], chunk.get("caption"), chunk["content"])))


def split_into_chunks(sections: list[dict]) -> list[dict]:
    """按段落切分，表格不限长。每块保留标题，仅章首块携带原始标题行。"""
    # 首页标题前的分页标记随原始标题一起保存。
    chunks = []
    page = None
    leading = ""
    for section in sections:
        raw = leading + section.get("raw_heading", "")
        leading = ""
        prefix = ""
        first = len(chunks)
        table = None
        for kind, piece in _pieces(section["content"]):
            if kind == "page":
                marker = _PAGE_MARKER.fullmatch(piece)
                page = int(marker[1] or marker[2])
                table = None
                prefix += piece
                continue
            if kind == "text":
                if table is not None:
                    closing = _CLOSE.match(piece)
                    if closing:
                        table["suffix"] += closing.group()
                        piece = piece[closing.end():]
                    if not piece.strip():
                        table["suffix"] += piece
                        continue
                    caption = re.sub(r"</?div\b[^>]*>", "", piece, flags=re.I).strip()
                    if _CAPTION.match(caption):
                        table["caption"] = caption
                        table["suffix"] += piece
                        table = None
                        continue
                if not piece.strip() or _DECORATION.fullmatch(piece):
                    prefix += piece
                    table = None
                    continue
            parts = [piece] if kind == "table" else _split_long(piece)
            for part in parts:
                chunks.append(dict(heading=section["heading"], page=page, raw_heading=raw,
                                   prefix=prefix, type=kind, content=part, suffix=""))
                raw = prefix = ""
            table = chunks[-1] if kind == "table" else None
            if table is not None:
                table["caption"] = ""
        if prefix and len(chunks) > first:
            chunks[-1]["suffix"] += prefix
        elif prefix and not raw:
            leading = prefix
        elif raw or prefix:
            chunks.append(dict(heading=section["heading"], page=page, raw_heading=raw,
                               prefix=prefix, type="heading", content="", suffix=""))
    if leading:
        if chunks:
            chunks[-1]["suffix"] += leading
        else:
            # 输入只有标记时保留一条元数据记录以便回拼。
            chunks.append(dict(heading="", page=page, raw_heading="", prefix=leading,
                               type="metadata", content="", suffix=""))
    return chunks
