"""路线查询：高德地理编码 + 驾车路径规划。"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

from ._common import _to_int
from .amap import _amap_get, _amap_key


class RouteInfo(BaseModel):
    """路线查询结果。"""

    origin: str
    destination: str
    mode: str
    distance_m: int | None = None
    duration_s: int | None = None
    summary: str = ""


RouteMode = Literal["driving", "bus"]
_COORDINATE = re.compile(r"^-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?$")


def lookup_route(
    origin: str, destination: str, mode: RouteMode = "driving"
) -> RouteInfo:
    """输入起点、终点和方式，返回距离、时间和路线摘要。

    项目里的 car/bus 都走高德驾车路径：bus 只取公路里程，不返回耗时；
    train/flight 不在本工具范围内。
    """
    origin = (origin or "").strip()
    destination = (destination or "").strip()
    if not origin or not destination:
        raise ValueError("起点和终点不能为空。")
    if mode not in {"driving", "bus"}:
        raise ValueError(f"不支持的出行方式：{mode}，可选 driving/bus。")

    api_key = _amap_key()
    origin_location = _resolve_place(origin, api_key)
    destination_location = _resolve_place(destination, api_key)
    path = _fetch_path(origin_location, destination_location, api_key)

    return RouteInfo(
        origin=origin,
        destination=destination,
        mode=mode,
        distance_m=_to_int(path.get("distance")),
        duration_s=None if mode == "bus" else _to_int(path.get("duration")),
        summary=_summarize(path),
    )


def _resolve_place(value: str, api_key: str) -> str:
    """地点名 → 经度,纬度；地理编码优先，查不到再用 POI 搜索兜底。"""
    if _COORDINATE.fullmatch(value):
        return value

    data = _amap_get("/v3/geocode/geo", {"address": value, "key": api_key})
    for item in data.get("geocodes") or []:
        location = item.get("location")
        if not location:
            continue
        # 高德对乱码/不存在的地址会模糊匹配到无关乡镇，必须核对返回地址。
        formatted = item.get("formatted_address")
        if not formatted or _matches_place(value, formatted):
            return location

    data = _amap_get(
        "/v3/place/text",
        {
            "keywords": value,
            "city": "全国",
            "offset": 1,
            "page": 1,
            "key": api_key,
        },
    )
    for item in data.get("pois") or []:
        location = item.get("location")
        if location and _matches_place(value, item.get("name"), item.get("address")):
            return location

    raise RuntimeError(f"无法解析地点：{value}")


def _matches_place(value: str, *texts: Any) -> bool:
    query = value.replace(" ", "").removesuffix("市")
    if not query:
        return False
    for text in texts:
        candidate = str(text or "").replace(" ", "")
        if not candidate:
            continue
        if query in candidate or candidate.removesuffix("市") in query:
            return True
    return False


def _fetch_path(origin: str, destination: str, api_key: str) -> dict[str, Any]:
    data = _amap_get(
        "/v3/direction/driving",
        {"origin": origin, "destination": destination, "key": api_key},
    )
    paths = (data.get("route") or {}).get("paths") or []
    if not paths:
        raise RuntimeError("未找到可用路线。")
    return paths[0]


def _summarize(path: dict[str, Any]) -> str:
    roads: dict[str, int] = {}
    for step in path.get("steps") or []:
        road = step.get("road")
        if isinstance(road, list):
            road = road[0] if road else ""
        road = str(road or "").strip()
        if not road:
            continue
        roads[road] = roads.get(road, 0) + (_to_int(step.get("distance")) or 0)
    if roads:
        ranked = sorted(roads, key=lambda name: roads[name], reverse=True)[:5]
        return "途经" + "、".join(ranked)

    texts = [
        str(step.get("instruction") or "").strip()
        for step in path.get("steps") or []
        if str(step.get("instruction") or "").strip()
    ]
    return "；".join(texts[:3]) or "已找到路线"
