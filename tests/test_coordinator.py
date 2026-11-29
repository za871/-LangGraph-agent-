"""Coordinator：意图判断、必填条件闸门与追问。"""

from __future__ import annotations

import pytest

from app.graph.nodes.coordinator import make_coordinator
from app.schema import TravelCoordination, initial_state
from conftest import StubModel, constraint, run


def test_valid_request_continues():
    updates, stub = run(
        "从上海去杭州玩三天，想坐高铁",
        TravelCoordination(
            intent="trip_plan",
            destination="杭州",
            origin="上海",
            transport_preference=["train"],
        ),
    )
    assert stub.calls == ["从上海去杭州玩三天，想坐高铁"]
    request = updates["travel_request"]
    assert request["intent"] == "trip_plan"
    assert request["destination"] == constraint("杭州")
    assert request["origin"] == constraint("上海")
    assert [item["value"] for item in request["transport_preference"]] == ["train"]
    assert request["start_date"] == constraint(None, "none", "missing")


def test_missing_origin_uses_model_reply():
    updates, _ = run(
        "帮我规划成都",
        TravelCoordination(
            intent="trip_plan",
            destination="成都",
            reply="请问从哪座城市出发？",
        ),
    )
    assert "travel_request" not in updates
    assert updates["final_report"] == "请问从哪座城市出发？"


def test_missing_origin_falls_back_to_fixed_reply():
    updates, _ = run(
        "帮我规划成都",
        TravelCoordination(intent="trip_plan", destination="成都"),
    )
    assert updates["final_report"] == "请补充目的地和出发地。"


def test_same_city_is_rejected():
    updates, _ = run(
        "从杭州去杭州",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="杭州", reply="同城请确认。"
        ),
    )
    assert "travel_request" not in updates
    assert updates["final_report"] == "同城请确认。"


def test_destination_info_needs_no_origin():
    updates, _ = run(
        "杭州有什么好玩的",
        TravelCoordination(intent="destination_info", destination="杭州"),
    )
    assert updates["travel_request"]["origin"] == constraint(None, "none", "missing")
    assert updates["travel_request"]["destination"] == constraint("杭州")
    assert updates["travel_request"]["intent"] == "destination_info"


def test_recommend_without_destination_asks_for_city():
    updates, _ = run("推荐点景点", TravelCoordination(intent="recommend_attractions"))
    assert updates["final_report"] == "请补充目的地。"


def test_chitchat_returns_reply():
    updates, _ = run(
        "你好",
        TravelCoordination(intent="chitchat", reply="你好！请告诉我旅行需求。"),
    )
    assert "travel_request" not in updates
    assert updates["final_report"] == "你好！请告诉我旅行需求。"


def test_coordinator_merges_previous_request():
    first, _ = run(
        "从上海去杭州玩",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="上海"
        ),
    )
    stub = StubModel(TravelCoordination(intent="trip_plan"))
    updates = make_coordinator(stub, trace=lambda _message: None)(
        {"question": "三天", "travel_request": first["travel_request"]}
    )
    assert updates["travel_request"]["destination"] == constraint("杭州")
    assert updates["travel_request"]["origin"] == constraint("上海")
    assert stub.known_calls == [first["travel_request"]]


def test_coordinator_reset_starts_new_trip():
    first, _ = run(
        "从上海去杭州玩",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="上海"
        ),
    )
    stub = StubModel(
        TravelCoordination(
            intent="trip_plan",
            destination="北京",
            origin="南京",
            reset=True,
        )
    )
    updates = make_coordinator(stub, trace=lambda _message: None)(
        {"question": "改去北京", "travel_request": first["travel_request"]}
    )
    assert updates["travel_request"]["destination"] == constraint("北京")
    assert updates["travel_request"]["origin"] == constraint("南京")


def test_empty_question_skips_model():
    stub = StubModel(TravelCoordination(intent="other"))
    updates = make_coordinator(stub, trace=lambda _message: None)(initial_state(""))
    assert "请输入旅行需求" in updates["final_report"]
    assert stub.calls == []


def test_missing_model_raises():
    with pytest.raises(ValueError) as exc:
        make_coordinator(None)
    assert "需要传入模型" in str(exc.value)
