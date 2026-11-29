"""契约校验：TravelRequest / PlanStep / TravelPlan / ToolResult。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schema import PlanStep, ToolError, ToolResult, TravelPlan, TravelRequest


def test_travel_request_validation():
    with pytest.raises(ValidationError) as exc:
        TravelRequest(intent="transport", destination="杭州")
    assert "出发地" in str(exc.value)

    assert TravelRequest(intent="destination_info", destination="杭州").origin.value is None
    assert (
        TravelRequest(intent="recommend_attractions", destination="北京").origin.value
        is None
    )

    with pytest.raises(ValidationError) as exc:
        TravelRequest(intent="destination_info", destination="  ")
    assert "地点不能为空" in str(exc.value)


def test_optional_conditions_are_not_required_by_intent():
    for intent in ("destination_info", "recommend_attractions"):
        request = TravelRequest(intent=intent, destination="杭州")
        assert request.origin.value is None
        assert request.duration_days.confirmation == "missing"
        assert request.budget.confirmation == "missing"

    trip = TravelRequest(intent="trip_plan", destination="杭州", origin="上海")
    assert trip.start_date.confirmation == "missing"
    assert trip.duration_days.confirmation == "missing"
    assert trip.budget.confirmation == "missing"


def test_plan_validation():
    # 路线/搜索步骤不再要求 query，参数由 Executor 从 TravelRequest 组装。
    assert PlanStep(action="search_route").query == ""
    assert PlanStep(action="search_attractions").query == ""

    with pytest.raises(ValidationError) as exc:
        PlanStep(action="ask_user")
    assert "question" in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        PlanStep(action="search_route", uses=["weather"])
    assert "uses" in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        TravelPlan(
            steps=[
                PlanStep(action="ask_user", question="玩几天？"),
                PlanStep(action="search_attractions", query="杭州景点"),
            ]
        )
    assert "ask_user" in str(exc.value)


def test_plan_step_records_used_conditions():
    route = PlanStep(
        action="search_route", query="上海到杭州",
        uses=["origin", "destination"],
    )
    assert route.uses == ["origin", "destination"]
    assert PlanStep(action="search_attractions", query="杭州景点").uses == []
    assert PlanStep(action="search_route", uses=["transport_preference"]).uses == [
        "transport_preference"
    ]


def test_plan_allows_four_steps():
    plan = TravelPlan(
        steps=[
            PlanStep(action="search_route", query="上海到杭州"),
            PlanStep(action="search_attractions", query="杭州景点"),
            PlanStep(action="search_dining", query="杭州餐饮"),
            PlanStep(action="search_accommodations", query="杭州住宿"),
        ]
    )
    assert len(plan.steps) == 4

    with pytest.raises(ValidationError):
        TravelPlan(
            steps=[
                PlanStep(action="search_attractions", query=f"杭州景点{index}")
                for index in range(5)
            ]
        )


def test_tool_result_validation():
    with pytest.raises(ValidationError) as exc:
        ToolResult(tool="search_attractions", status="ok", query="杭州")
    assert "result" in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        ToolResult(tool="search_route", status="error", query="上海→杭州")
    assert "error" in str(exc.value)

    with pytest.raises(ValidationError):
        ToolResult(tool="search_route", status="error", query="上海→杭州", error="超时")

    empty = ToolResult(tool="search_dining", status="empty", query="杭州本帮菜")
    assert empty.result == []
    assert empty.error is None
    assert empty.retryable is False

    with pytest.raises(ValidationError):
        ToolResult(
            tool="search_dining", status="ok", query="杭州",
            result=[], error=ToolError(code="provider_error", message="x"),
        )

    not_retryable = ToolResult(
        tool="search_dining", status="ok", query="杭州", result=[], retryable=True
    )
    assert not_retryable.retryable is False
