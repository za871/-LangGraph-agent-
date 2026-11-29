"""Planner：组装查询计划、追问与计划校验。"""

from __future__ import annotations

from app.graph.nodes.planner import make_planner
from app.schema import PlanStep, TravelPlan
from conftest import StubModel


def test_planner_plans_route_and_attractions():
    plan = TravelPlan(
        steps=[
            PlanStep(action="search_route", query="上海到杭州高铁"),
            PlanStep(action="search_attractions", query="杭州西湖附近景点"),
        ]
    )
    model = StubModel(plan_result=plan)
    updates = make_planner(model, trace=lambda _message: None)(
        {
            "question": "从上海去杭州玩三天",
            "travel_request": {"intent": "trip_plan"},
        }
    )
    assert model.plan_calls[0]["user_request"] == "从上海去杭州玩三天"
    assert [step["action"] for step in updates["plan"]["steps"]] == [
        "search_route",
        "search_attractions",
    ]
    assert "final_report" not in updates


def test_planner_asks_for_missing_info():
    plan = TravelPlan(
        steps=[PlanStep(action="ask_user", question="打算玩几天？")]
    )
    updates = make_planner(StubModel(plan_result=plan), trace=lambda _message: None)(
        {"travel_request": {"intent": "trip_plan"}}
    )
    assert updates["final_report"] == "打算玩几天？"
    assert updates["plan"]["steps"][0]["action"] == "ask_user"


def test_planner_without_request_asks():
    updates = make_planner(StubModel(), trace=lambda _message: None)({})
    assert "请先提供目的地和出发地" in updates["final_report"]


def test_planner_rejects_invalid_plan_before_execution():
    updates = make_planner(
        StubModel(plan_result={"steps": [{"action": "ask_user", "question": ""}]}),
        trace=lambda _message: None,
    )({"travel_request": {"intent": "destination_info"}})

    assert "计划无效" in updates["final_report"]
    assert "question" in updates["final_report"]
    assert "plan" not in updates
