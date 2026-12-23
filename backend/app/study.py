"""Grounded research proposals and counts over unique paper versions."""
from collections import Counter
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError


PROMPT = """
用户启用了研究设计。根据问题和材料选择分析维度。answer 只写有出处的观察、分歧和局限。
不要把假设、预期或上轮建议当作实验结果。主题归纳和方案按需提供，无需为了填字段编造内容。
在同一 JSON 增加 topics 和 proposal，格式如下：
"topics":[{"name":"主题短语","refs":["E1.1"]}],
"proposal":{"hypothesis":"可检验的假设","basis":"已有观察","refs":["E1.1"],
"gap":"冲突证据或尚缺的验证","control":"干预组、对照组与控制变量",
"metric":"指标及比较方法","falsifier":"何种可观察结果会否定假设"}
refs 只填 answer 已引用的短摘编号，不带方括号。各字段用纯文本，不内嵌编号、链接或页码。
主题合并同义项，最多六组。所有观察和反例必须来自证据。建议尚未实施，不保证新颖性。
未要求实验或缺少依据时可省略 proposal。只有问题无法充分回答时才设 incomplete 为 true。"""


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    refs: list[str] = Field(min_length=1, max_length=30)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True,
                              str_min_length=1, str_max_length=600)
    hypothesis: str
    basis: str
    refs: list[str] = Field(min_length=1, max_length=30)
    gap: str
    control: str
    metric: str
    falsifier: str


def validate_item(model, raw, allowed):
    try:
        item = model.model_validate(raw).model_dump()
    except ValidationError:
        return None
    if not set(item["refs"]).issubset(allowed):
        return None
    if any(re.search(r"\[E\d|https?://|第\s*\d+\s*页|\x00", v)
           for v in item.values() if isinstance(v, str)):
        return None
    item["refs"] = list(dict.fromkeys(item["refs"]))
    return item


def summarize(papers, citations, fact):
    years = {name:r.publication_year for name,r in papers.items()}
    counts = Counter(y for y in years.values() if y is not None)
    by_ref = {c["evidence"]:c["paper"] for c in citations}
    groups = {}
    for raw in fact.get("topics", [])[:6]:
        item = validate_item(Topic, raw, by_ref)
        if item:
            key = item["name"].casefold()
            group = groups.setdefault(key, dict(name=item["name"], refs=[]))
            group["refs"] = list(dict.fromkeys(group["refs"] + item["refs"]))
    for group in groups.values():
        names = {by_ref[ref] for ref in group["refs"]}
        group.update(count=len(names), papers=[p for p in papers if p in names])
    note = "统计限于本轮文库范围，引用频次不能证明整个领域的热度或时间趋势。"
    return dict(total=len(years), years=years, distribution=dict(sorted(counts.items())),
                unknown=sum(y is None for y in years.values()), note=note,
                topics=list(groups.values()), proposal=validate_item(Proposal, fact.get("proposal"), by_ref))
