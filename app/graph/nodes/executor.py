"""Executor：按计划动作查找固定执行函数，每个步骤只调用一次。

Planner 只决定查什么；出发地、目的地、交通方式等参数由程序从 TravelRequest
组装，不接受模型临时生成的工具参数，也没有 ReAct 或兜底重查。
"""

from __future__ import annotations

import os
from typing import Any, Callable

from requests import RequestException

from app.constraints import is_confirmed, value_of, values_of
from app.schema import ToolError, ToolResult
from app.tools import (
    lookup_route,
    recommend_attractions,
    search_accommodations,
    search_attractions,
    search_dining,
)

Plan = dict[str, Any]
Request = dict[str, Any]
Lookups = dict[str, Callable[..., Any]]


def make_executor(
    *,
    trace: Callable[[str], None] | None = None,
    route_lookup: Callable[[str, str, str], Any] | None = None,
    recommend_lookup: Callable[[str, int], Any] | None = None,
    attraction_lookup: Callable[..., Any] | None = None,
    dining_lookup: Callable[..., Any] | None = None,
    accommodation_lookup: Callable[..., Any] | None = None,
):
    """创建 executor 节点；查询函数都可注入，测试不访问网络。"""
    lookups: Lookups = {
        "search_attractions": attraction_lookup or search_attractions,
        "search_dining": dining_lookup or search_dining,
        "search_accommodations": accommodation_lookup or search_accommodations,
        "search_route": route_lookup or lookup_route,
        "recommend_places": recommend_lookup or recommend_attractions,
    }
    log = trace or (lambda _message: None)

    def executor(state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plan") or {}
        steps = plan.get("steps") or []
        request = state.get("travel_request") or {}

        results: list[ToolResult] = []
        for step in steps:
            handler = ACTION_HANDLERS.get(step.get("action"))
            # ask_user 和未知动作不产生查询结果。
            if handler is None:
                continue
            blocked = _blocked_by_conditions(step, request)
            results.append(blocked or handler(step, request, lookups))

        log(f"executor → {len(results)} 条查询结果")
        return {"tool_results": [result.model_dump() for result in results]}

    return executor


# ---------------------------------------------------------------------------
# 动作 → 固定执行函数
# ---------------------------------------------------------------------------


def run_route(step: Plan, request: Request, lookups: Lookups) -> ToolResult:
    query = _query(step)
    origin = str(value_of(request.get("origin")) or "").strip()
    destination = str(value_of(request.get("destination")) or "").strip()
    if not origin or not destination:
        return _missing("search_route", query, "路线查询缺少起点或终点。")

    mode, problem = _route_mode(request)
    query_text = f"{origin}→{destination}"
    if problem is not None:
        return ToolResult(
            tool="search_route", status="error", query=query_text, error=problem,
        )

    try:
        info = lookups["search_route"](origin, destination, mode)
        result = _dump(info)
    except Exception as exc:
        return _error_result("search_route", query_text, exc)

    return ToolResult(
        tool="search_route",
        status="ok" if result.get("distance_m") is not None else "empty",
        query=query_text, result=result,
    )


def run_attractions(step: Plan, request: Request, lookups: Lookups) -> ToolResult:
    return _search(step, request, "search_attractions", lookups)


def run_dining(step: Plan, request: Request, lookups: Lookups) -> ToolResult:
    return _search(step, request, "search_dining", lookups)


def run_accommodations(step: Plan, request: Request, lookups: Lookups) -> ToolResult:
    return _search(step, request, "search_accommodations", lookups)


def run_recommendation(step: Plan, request: Request, lookups: Lookups) -> ToolResult:
    query = _query(step)
    city = str(value_of(request.get("destination")) or query or "").strip()
    if not city:
        return _missing("recommend_places", query, "推荐景点缺少目的地城市。")

    try:
        items = lookups["recommend_places"](city, 5)
        result = {"city": city, "items": [_dump(item) for item in items]}
    except Exception as exc:
        return _error_result("recommend_places", city, exc)

    return ToolResult(
        tool="recommend_places", status="ok" if result["items"] else "empty",
        query=city, result=result,
    )


ACTION_HANDLERS: dict[str, Callable[[Plan, Request, Lookups], ToolResult]] = {
    "search_route": run_route,
    "search_attractions": run_attractions,
    "search_dining": run_dining,
    "search_accommodations": run_accommodations,
    "recommend_places": run_recommendation,
}


# ---------------------------------------------------------------------------
# 参数构造与结果封装
# ---------------------------------------------------------------------------


def _search(step: Plan, request: Request, tool: str, lookups: Lookups) -> ToolResult:
    city, keyword = _search_args(_query(step), request)
    if not city:
        return _missing(tool, _query(step), "搜索缺少目的地城市。")

    query_text = _search_query(city, keyword)
    try:
        found = lookups[tool](city, keyword, 10)
        data = _dump(found)
    except Exception as exc:
        return _error_result(tool, query_text, exc)

    if not isinstance(data, dict):
        data = {"city": city, "items": list(data or [])}
    data.setdefault("city", city)
    items = list(data.get("items") or [])
    data["items"] = items
    return ToolResult(
        tool=tool, status="ok" if items else "empty",
        query=query_text, result=data,
    )


def _search_args(query: str, request: Request) -> tuple[str, str | None]:
    """城市以校验过的目的地为准；query 去掉城市和类别词后作为可选关键词。"""
    city = str(value_of(request.get("destination")) or "").strip()
    if not city:
        return "", None
    bare = city.removesuffix("市")
    keyword = query.replace(city, "", 1).replace(bare, "", 1)
    for word in (
        "一日游", "二日游", "三日游", "四日游", "五日游",
        "景点", "美食", "餐饮", "餐厅", "住宿", "酒店",
        "必去", "推荐", "经典", "攻略", "行程", "旅游", "游玩", "好玩",
    ):
        keyword = keyword.replace(word, "")
    keyword = keyword.strip(" 　，,、")
    if keyword in {city, bare}:
        keyword = ""
    return city, keyword or None


def _search_query(city: str, keyword: str | None) -> str:
    return f"{city}{keyword}" if keyword else city


def _query(step: Plan) -> str:
    return str(step.get("query") or "").strip()


def _blocked_by_conditions(step: Plan, request: Request) -> ToolResult | None:
    """uses 声明的条件尚未确认时不调用工具，直接记录缺失参数。"""
    pending = [
        name for name in step.get("uses") or []
        if not is_confirmed(request.get(name))
    ]
    if not pending:
        return None
    return _missing(
        str(step.get("action") or ""), _query(step),
        f"以下条件尚未确认：{'、'.join(pending)}。",
    )


def _missing(tool: str, query: str, message: str) -> ToolResult:
    return ToolResult(
        tool=tool, status="error", query=query,
        error=ToolError(code="missing_parameter", message=message),
    )


def _error_result(tool: str, query: str, exc: Exception) -> ToolResult:
    code, retryable = _classify(exc)
    return ToolResult(
        tool=tool, status="error", query=query,
        error=ToolError(code=code, message=_safe_error(exc)),
        retryable=retryable,
    )


def _classify(exc: Exception) -> tuple[str, bool]:
    """参数问题不可重试；临时接口故障可标记为稍后重试。"""
    if isinstance(exc, ValueError):
        return "parameter_error", False

    message = str(exc)
    if message.startswith(("未配置", "缺少")):
        return "internal_error", False
    if message.startswith("无法解析地点"):
        return "parameter_error", False
    if isinstance(exc, (RuntimeError, RequestException, TimeoutError, ConnectionError)):
        return "provider_error", True
    return "internal_error", False


def _route_mode(request: Request) -> tuple[str | None, ToolError | None]:
    """项目交通偏好 → 路线工具模式；train/flight 没有数据源。"""
    preferences = values_of(request.get("transport_preference"))
    for mode in preferences:
        if mode == "car":
            return "driving", None
        if mode == "bus":
            return "bus", None
    if preferences:
        return None, ToolError(
            code="unsupported_mode", message="暂不支持火车/航班路线查询。"
        )
    return "driving", None


def _dump(value: Any) -> Any:
    return value.model_dump() if hasattr(value, "model_dump") else value


def _safe_error(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    for key in (os.getenv("AMAP_API_KEY"), os.getenv("TAVILY_API_KEY")):
        if key:
            text = text.replace(key, "***")
    return text[:200]
