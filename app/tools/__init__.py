"""外部工具包：地点、路线、分类搜索与景点推荐。

按外部依赖拆分：
    place.py      Tavily 地点查询
    route.py      高德路线查询
    poi.py        高德 POI 分类搜索
    recommend.py  高德 POI + Tavily 景点推荐
    amap.py       高德 HTTP 客户端
    tavily.py     Tavily 客户端
"""

from __future__ import annotations

from .place import PlaceInfo, lookup_place
from .poi import (
    POI_CATEGORIES,
    search_accommodations,
    search_attractions,
    search_dining,
)
from .recommend import recommend_attractions
from .route import RouteInfo, RouteMode, lookup_route

__all__ = [
    "POI_CATEGORIES",
    "PlaceInfo",
    "RouteInfo",
    "RouteMode",
    "lookup_place",
    "lookup_route",
    "recommend_attractions",
    "search_accommodations",
    "search_attractions",
    "search_dining",
]
