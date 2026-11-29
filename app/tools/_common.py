"""tools 包共享常量与高德/POI 字段读取助手。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

# 项目根目录，用于定位 .env。
ROOT = Path(__file__).resolve().parents[2]


def _first(value: Any) -> Any:
    """高德部分字段可能返回单元素列表，统一取第一个。"""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _text(value: Any) -> str:
    value = _first(value)
    return "" if value is None else str(value).strip()


def _to_float(value: Any) -> float | None:
    try:
        return float(_first(value))
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _biz(poi: dict[str, Any]) -> dict[str, Any]:
    # extensions=all 时 biz_ext 可能被包成列表，取第一条。
    biz = _first(poi.get("biz_ext"))
    return biz if isinstance(biz, dict) else {}
