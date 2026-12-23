from typing import Literal

from pydantic import BaseModel, Field

Task = Literal["text", "table", "formula"]


class Result(BaseModel):
    text: str
    tables: list[str]
    formulas: list[str]
    reached_token_limit: bool = False


class Page(Result):
    page: int


class PDFResult(BaseModel):
    total_pages: int
    pages: list[Page]


class Chat(BaseModel):
    model: Literal["glm-ocr", "PP-StructureV3"]
    messages: list[dict]
    stream: Literal[False] = False
    max_tokens: int = Field(default=1024, ge=1, le=4096)
