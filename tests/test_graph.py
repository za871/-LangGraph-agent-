"""主图端到端：checkpointer、路由分支与工具结果播报。"""

from __future__ import annotations

from unittest.mock import patch

from langchain_core.messages import HumanMessage

from app.graph import build_graph
from app.graph.nodes.executor import make_executor
from app.schema import (
    Attraction,
    AttractionItem,
    AttractionSearchResult,
    PlanStep,
    TravelCoordination,
    TravelPlan,
    initial_state,
)
from app.tools import RouteInfo
from conftest import GRAPH_CONFIG, StubModel


def test_graph_checkpointer_keeps_request():
    model = StubModel(
        TravelCoordination(intent="trip_plan", destination="杭州", origin="上海"),
        TravelPlan(steps=[PlanStep(action="ask_user", question="玩几天？")]),
    )
    graph = build_graph(model, trace=lambda _message: None)
    config = {"configurable": {"thread_id": "persist-test"}}

    first = graph.invoke(initial_state("从上海去杭州玩"), config)
    assert first["travel_request"]["destination"]["value"] == "杭州"

    second = graph.invoke(
        {"question": "三天", "messages": [HumanMessage(content="三天")]}, config
    )
    assert second["travel_request"]["destination"]["value"] == "杭州"
    assert graph.get_state(config).values["travel_request"]["origin"]["value"] == "上海"


def test_graph_returns_request():
    def fake_route(origin, destination, mode):
        return RouteInfo(
            origin=origin,
            destination=destination,
            mode=mode,
            distance_m=1000,
            duration_s=600,
            summary="途经连霍高速",
        )

    model = StubModel(
        TravelCoordination(intent="transport", destination="西安", origin="北京"),
        TravelPlan(steps=[PlanStep(action="search_route", query="北京到西安驾车")]),
        report_result="北京到西安约 1000 公里。",
    )
    executor = make_executor(route_lookup=fake_route)
    with patch("app.graph.build_graph.make_executor", lambda **kwargs: executor):
        graph = build_graph(model, trace=lambda _message: None)
        result = graph.invoke(initial_state("从北京到西安怎么走"), GRAPH_CONFIG)

    assert result["travel_request"]["destination"]["value"] == "西安"
    assert result["plan"]["steps"][0]["action"] == "search_route"
    assert result["tool_results"][0]["status"] == "ok"
    assert "查询状态" in result["final_report"]


def test_graph_clarifies_when_planner_asks():
    model = StubModel(
        TravelCoordination(intent="trip_plan", destination="杭州", origin="上海"),
        TravelPlan(steps=[PlanStep(action="ask_user", question="打算玩几天？")]),
    )
    result = build_graph(model, trace=lambda _message: None).invoke(
        initial_state("从上海去杭州玩"), GRAPH_CONFIG
    )
    assert result["final_report"] == "打算玩几天？"
    assert result["plan"]["steps"][0]["action"] == "ask_user"


def test_graph_answers_attraction_recommendation():
    model = StubModel(
        TravelCoordination(intent="recommend_attractions", destination="北京"),
        TravelPlan(steps=[PlanStep(action="recommend_places", query="北京景点推荐")]),
        report_result="推荐 5 个北京景点。",
    )
    executor = make_executor(
        recommend_lookup=lambda city, limit: [
            Attraction(name=f"景点{index}", rating=4.5) for index in range(limit)
        ]
    )
    with patch("app.graph.build_graph.make_executor", lambda **kwargs: executor):
        result = build_graph(model, trace=lambda _message: None).invoke(
            initial_state("我想去北京"), GRAPH_CONFIG
        )

    assert result["travel_request"]["intent"] == "recommend_attractions"
    assert result["tool_results"][0]["tool"] == "recommend_places"
    assert "推荐「北京」：成功" in result["final_report"]


def test_graph_reports_when_tool_results_exist():
    model = StubModel(
        TravelCoordination(intent="trip_plan", destination="杭州", origin="上海"),
        TravelPlan(steps=[PlanStep(action="search_attractions", query="西湖")]),
        report_result="已查到西湖。",
    )
    executor = make_executor(
        attraction_lookup=lambda city, keyword, limit: AttractionSearchResult(
            city=city, items=[AttractionItem(name="西湖", address="浙江省杭州市西湖区")]
        )
    )
    with patch("app.graph.build_graph.make_executor", lambda **kwargs: executor):
        result = build_graph(model, trace=lambda _message: None).invoke(
            initial_state("从上海去杭州玩"), GRAPH_CONFIG
        )

    assert result["final_report"].startswith("已查到西湖。")
    assert "查询状态" in result["final_report"]
    assert "景点「杭州西湖」：成功" in result["final_report"]
    assert result["tool_results"][0]["status"] == "ok"
