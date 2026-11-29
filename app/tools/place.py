"""地点查询：Tavily 搜索地名，返回标准名称和地址。"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from .tavily import _tavily_client, tavily_api_key


class PlaceInfo(BaseModel):
    """地点查询结果。"""

    name: str
    address: str | None = None
    source: str | None = None


def lookup_place(name: str, *, client: Any = None) -> PlaceInfo:
    """输入地点名称，返回标准名称、地址和来源。"""
    name = (name or "").strip()
    if not name:
        raise ValueError("地点名称不能为空。")

    if client is None:
        api_key = tavily_api_key()
        if not api_key:
            raise RuntimeError("未配置 TAVILY_API_KEY：请在项目 .env 中填写。")
        client = _tavily_client(api_key)

    response = client.search(
        query=f"{name} 地址",
        search_depth="basic",
        max_results=3,
    )
    results = response.get("results") or []
    texts = [str(item.get("content") or "") for item in results]
    return PlaceInfo(
        name=_canonical_name(name, results),
        address=_find_address(texts),
        source=results[0].get("url") if results else None,
    )


def _canonical_name(query: str, results: list[dict[str, Any]]) -> str:
    """从搜索结果标题里取一个更标准的名称，取不到就保留输入。"""
    candidates = []
    for item in results:
        title = str(item.get("title") or "").strip()
        if query not in title:
            continue
        name = _clean_title(title)
        if name and query in name:
            candidates.append(name)
    return min(candidates, key=len) if candidates else query


_TITLE_SUFFIXES = (
    "游玩攻略简介", "旅游攻略", "游玩攻略", "景点介绍", "景区介绍",
    "门票价格", "开放时间", "门票", "地址", "官网",
)


def _clean_title(title: str) -> str:
    """切掉站点、栏目和 SEO 后缀，只保留地点名。"""
    text = re.split(r"[,，|/]", title, maxsplit=1)[0]
    text = re.split(r"\s*[-_–—]\s*|[（(\[]", text, maxsplit=1)[0]
    for suffix in _TITLE_SUFFIXES:
        text = text.removesuffix(suffix)
    return text.strip()


_ADDRESS = re.compile(r"(?:地址|位于|地处)\s*[:：]?\s*([^\n。；;，,]{4,80})")


def _find_address(texts: list[str]) -> str | None:
    for text in texts:
        match = _ADDRESS.search(text)
        if match:
            address = match.group(1).strip(" 　，,。")
            if len(address) >= 4:
                return address
    return None
