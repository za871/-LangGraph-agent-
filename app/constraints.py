"""行程条件的结构化读写与多轮合并规则。

来源（source）说明值从哪来，确认状态（confirmation）说明能否当作确定条件。
合并时用户明确值可以覆盖，模型推断值只能补空缺。
"""

from __future__ import annotations

from typing import Any

from app.schema import CONDITION_FIELDS, ConstraintValue, TravelCoordination


def constraint_of(value: Any) -> ConstraintValue:
    """把状态里的裸值或字典统一转成 ConstraintValue。"""
    if isinstance(value, ConstraintValue):
        return value
    if isinstance(value, dict):
        return ConstraintValue(**value)
    if value is None or value == "":
        return ConstraintValue()
    return ConstraintValue(value=value, source="user_explicit", confirmation="confirmed")


def value_of(field: Any) -> Any:
    """取出条件值；兼容 ConstraintValue、序列化字典和测试里的裸值。"""
    if isinstance(field, ConstraintValue):
        return field.value
    if isinstance(field, dict):
        return field.get("value")
    return field


def values_of(fields: Any) -> list[Any]:
    """取出列表条件的非空值（如交通偏好）。"""
    return [
        value
        for item in fields or []
        if (value := value_of(item)) not in (None, "")
    ]


def is_confirmed(field: Any) -> bool:
    """条件是否已由用户确认；裸值（测试/手写状态）视为已确认。"""
    if isinstance(field, list):
        return bool(field) and all(is_confirmed(item) for item in field)
    if isinstance(field, ConstraintValue):
        return field.value is not None and field.confirmation == "confirmed"
    if isinstance(field, dict):
        return field.get("value") is not None and field.get("confirmation") == "confirmed"
    return field not in (None, "")


def merge_request(
    known: dict[str, Any] | None,
    decision: TravelCoordination,
    *,
    reset: bool = False,
) -> dict[str, Any]:
    """把本轮条件补丁合并到当前行程状态。

    - reset=True 时先清空上一行程；
    - 用户明确值覆盖旧值并保持已确认；
    - 模型推断值只补空缺，保持未确认；
    - 本轮没有提到的字段原样保留。
    """
    base = {} if reset else dict(known or {})
    merged: dict[str, Any] = {"intent": decision.intent}

    for name in CONDITION_FIELDS:
        existing = constraint_of(base.get(name))
        patch = getattr(decision, name)
        merged[name] = _merge_scalar(existing, patch).model_dump()

    existing_preferences = [
        constraint_of(item) for item in base.get("transport_preference") or []
    ]
    merged["transport_preference"] = [
        item.model_dump()
        for item in _merge_list(existing_preferences, decision.transport_preference)
    ]
    return merged


def _merge_scalar(existing: ConstraintValue, patch: ConstraintValue) -> ConstraintValue:
    if patch.value is None:
        return existing
    if patch.source == "user_explicit":
        return patch
    # 模型推断值只能补空缺，不能覆盖已有值。
    return patch if existing.value is None else existing


def _merge_list(
    existing: list[ConstraintValue], patch: list[ConstraintValue]
) -> list[ConstraintValue]:
    values = [item for item in patch if item.value is not None]
    if not values:
        return existing
    if any(item.source == "user_explicit" for item in values):
        return values
    return existing or values
