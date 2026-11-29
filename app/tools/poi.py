"""分类搜索：高德 POI（景点 / 餐饮 / 住宿）。"""

from __future__ import annotations

from typing import Any

from app.schema import (
    AccommodationItem,
    AccommodationSearchResult,
    AttractionItem,
    AttractionSearchResult,
    DiningItem,
    DiningSearchResult,
)

from ._common import _biz, _text, _to_float
from .amap import _amap_get, _amap_key

# 高德 POI 类别映射集中在这里；提示词和调用方都不要另写类别码。
POI_CATEGORIES: dict[str, dict[str, Any]] = {
    "attractions": {
        "types": "110000",
        "keyword": "景点",
        "exclude": ("停车场", "售票", "旅行社", "游客中心", "服务中心"),
    },
    "dining": {
        "types": "050000",
        "keyword": "餐厅",
        "exclude": ("停车场", "外卖", "配送"),
    },
    "accommodations": {
        "types": "100000",
        "keyword": "酒店",
        "exclude": ("停车场", "售楼", "中介", "预订"),
    },
}


def search_attractions(
    city: str, keyword: str | None = None, limit: int = 10
) -> AttractionSearchResult:
    """按城市搜索景点；keyword 可选，用于缩小范围。"""
    rows = _search_pois("attractions", city, keyword, limit)
    return AttractionSearchResult(
        city=city.strip(), items=[_to_attraction_item(row) for row in rows]
    )


def search_dining(
    city: str, keyword: str | None = None, limit: int = 10
) -> DiningSearchResult:
    """按城市搜索餐饮；keyword 可写菜系或店名。"""
    rows = _search_pois("dining", city, keyword, limit)
    return DiningSearchResult(
        city=city.strip(), items=[_to_dining_item(row) for row in rows]
    )


def search_accommodations(
    city: str, keyword: str | None = None, limit: int = 10
) -> AccommodationSearchResult:
    """按城市搜索住宿；keyword 可写区域或类型。"""
    rows = _search_pois("accommodations", city, keyword, limit)
    return AccommodationSearchResult(
        city=city.strip(), items=[_to_accommodation_item(row) for row in rows]
    )


def _search_pois(
    kind: str, city: str, keyword: str | None, limit: int
) -> list[dict[str, Any]]:
    city = (city or "").strip()
    if not city:
        raise ValueError("城市不能为空。")
    spec = POI_CATEGORIES[kind]
    limit = max(int(limit or 10), 1)
    params = {
        "keywords": (keyword or "").strip() or spec["keyword"],
        "city": city,
        "citylimit": "true",
        "sortrule": "weight",
        # 多取一些候选给本地过滤，高德单页上限 25。
        "offset": min(max(limit * 2, 10), 25),
        "page": 1,
        "extensions": "all",
        "types": spec["types"],
        "key": _amap_key(),
    }
    pois = _amap_get("/v3/place/text", params).get("pois")
    rows = _clean_category_pois(pois, spec["types"][:2], spec["exclude"])
    return rows[:limit]


def _clean_category_pois(
    rows: Any, prefix: str, exclude: tuple[str, ...]
) -> list[dict[str, Any]]:
    """只保留目标类别前缀的 POI，过滤无关名称并按名称去重。"""
    pois, seen = [], set()
    for row in rows or []:
        name = _text(row.get("name"))
        code = _text(row.get("typecode"))
        if not name or name in seen or any(word in name for word in exclude):
            continue
        if code and not code.startswith(prefix):
            continue
        seen.add(name)
        pois.append(row)
    return pois


def _to_attraction_item(poi: dict[str, Any]) -> AttractionItem:
    return AttractionItem(
        name=_text(poi.get("name")),
        address=_text(poi.get("address")) or None,
        category=_poi_label(poi),
        rating=_to_float(_biz(poi).get("rating")),
    )


def _to_dining_item(poi: dict[str, Any]) -> DiningItem:
    return DiningItem(
        name=_text(poi.get("name")),
        address=_text(poi.get("address")) or None,
        # 餐饮的 tag 常是招牌菜列表，菜系优先取 type 最后一级。
        cuisine=_type_label(poi) or _poi_label(poi),
        rating=_to_float(_biz(poi).get("rating")),
        price_level=_price_level(poi),
    )


def _to_accommodation_item(poi: dict[str, Any]) -> AccommodationItem:
    return AccommodationItem(
        name=_text(poi.get("name")),
        address=_text(poi.get("address")) or None,
        accommodation_type=_poi_label(poi),
        rating=_to_float(_biz(poi).get("rating")),
        price_level=_price_level(poi, prefix="参考价"),
    )


def _poi_label(poi: dict[str, Any]) -> str | None:
    """优先用高德 tag，其次取 type 的最后一级（如“本帮江浙菜”）。"""
    tag = _text(poi.get("tag"))
    if tag:
        return tag
    return _type_label(poi)


def _type_label(poi: dict[str, Any]) -> str | None:
    parts = [part.strip() for part in _text(poi.get("type")).split(";") if part.strip()]
    return parts[-1] if parts else None


def _price_level(poi: dict[str, Any], *, prefix: str = "人均") -> str | None:
    cost = _to_float(_biz(poi).get("cost"))
    return f"{prefix}{cost:g}元" if cost else None
