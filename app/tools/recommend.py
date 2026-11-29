"""景点推荐：高德 POI 排序 + Tavily 补介绍。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.schema import Attraction

from ._common import _biz, _text, _to_float
from .amap import _amap_get, _amap_key
from .poi import POI_CATEGORIES, _clean_category_pois
from .tavily import _tavily_client, tavily_api_key


def recommend_attractions(
    city: str, limit: int = 5, *, intro_client: Any = None
) -> list[Attraction]:
    """输入城市，返回推荐度最高的景点；介绍抓不到时留空，不影响列表。"""
    city = (city or "").strip()
    if not city:
        raise ValueError("城市不能为空。")

    rows = _rank_pois(_poi_rows(city, limit), limit)
    items = [_to_attraction(row) for row in rows]
    # 测试可以传入替身；正常运行时按环境变量决定是否补介绍。
    client = intro_client if intro_client is not None else _intro_client()
    if client is not None and items:
        _fill_intros(items, city, client)
    return items


def _poi_rows(city: str, limit: int) -> list[dict[str, Any]]:
    # 先按“风景名胜”检索；候选不足时再放宽类别查一次。
    base = {"keywords": "景点", "city": city, "citylimit": "true",
            "sortrule": "weight", "offset": 20, "page": 1,
            "extensions": "all", "key": _amap_key()}
    rows = _clean_pois(_amap_get("/v3/place/text", {**base, "types": "110000"}).get("pois"))
    if len(rows) < limit:
        rows = _merge_pois(rows, _clean_pois(_amap_get("/v3/place/text", base).get("pois")))
    return rows


def _clean_pois(rows: Any) -> list[dict[str, Any]]:
    spec = POI_CATEGORIES["attractions"]
    return _clean_category_pois(rows, "11", spec["exclude"])


def _merge_pois(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = {_text(row.get("name")) for row in first}
    return first + [row for row in second if _text(row.get("name")) not in names]


def _rank_pois(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    # 高德没有公开评论数，同分时保持高德综合排序。
    return sorted(rows, key=_attraction_score, reverse=True)[:limit]


def _attraction_score(poi: dict[str, Any]) -> float:
    rating = _to_float(_biz(poi).get("rating")) or 3.5
    tag = f"{_text(poi.get('tag'))}{_text(poi.get('type'))}"
    bonus = 0.8 if "5A" in tag else 0.4 if "4A" in tag else 0.0
    return rating + bonus


def _to_attraction(poi: dict[str, Any]) -> Attraction:
    biz = _biz(poi)
    tag = _text(poi.get("tag"))
    return Attraction(
        name=_text(poi.get("name")),
        address=_text(poi.get("address")) or None,
        rating=_to_float(biz.get("rating")),
        level=next((name for name in ("5A", "4A", "3A") if name in tag), None),
        ticket=_text(biz.get("cost")) or None,
        score=round(_attraction_score(poi), 2),
    )


def _fill_intros(items: list[Attraction], city: str, client: Any) -> None:
    # 每条并行抓一句摘要；失败只丢介绍，不中断整个推荐。
    def one(item: Attraction) -> None:
        try:
            found = client.search(query=f"{city}{item.name} 景点介绍",
                                   search_depth="basic", max_results=1)
            hit = (found.get("results") or [{}])[0]
            item.intro = (hit.get("content") or "").strip()[:180] or None
            item.source = hit.get("url")
        except Exception:
            return

    with ThreadPoolExecutor(max_workers=max(len(items), 1)) as pool:
        list(pool.map(one, items))


def _intro_client() -> Any:
    api_key = tavily_api_key()
    if not api_key:
        return None
    return _tavily_client(api_key)
