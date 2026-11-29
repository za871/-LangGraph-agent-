"""ConstraintValue 归一化，以及 Coordinator 多轮合并规则。"""

from __future__ import annotations

from app.schema import ConstraintValue, TravelCoordination
from conftest import constraint, coordinator_turn, run


def test_constraint_value_normalizes_source_and_confirmation():
    inferred = ConstraintValue(value="2026-04-04", source="model_inferred")
    assert inferred.source == "model_inferred"
    assert inferred.confirmation == "unconfirmed"

    forced = ConstraintValue(
        value="2026-04-04", source="model_inferred", confirmation="confirmed"
    )
    assert forced.confirmation == "unconfirmed"

    blank = ConstraintValue(
        value="  ", source="user_explicit", confirmation="confirmed"
    )
    assert blank.value is None
    assert blank.source == "none"
    assert blank.confirmation == "missing"

    explicit = ConstraintValue(
        value="杭州", source="user_explicit", confirmation="confirmed",
        original_text="去杭州",
    )
    assert explicit.confirmation == "confirmed"
    assert explicit.original_text == "去杭州"


def test_coordinator_merges_multiple_turns_without_losing_fields():
    first, _ = run(
        "从上海去杭州玩",
        TravelCoordination(intent="trip_plan", destination="杭州", origin="上海"),
    )
    second = coordinator_turn(
        "4月4日出发",
        TravelCoordination(
            intent="trip_plan",
            start_date={
                "value": "2026-04-04",
                "source": "user_explicit",
                "confirmation": "confirmed",
                "original_text": "4月4日出发",
            },
        ),
        first["travel_request"],
    )["travel_request"]
    third = coordinator_turn(
        "玩三天，预算5000",
        TravelCoordination(intent="trip_plan", duration_days=3, budget=5000),
        second,
    )["travel_request"]

    assert third["destination"] == constraint("杭州")
    assert third["origin"] == constraint("上海")
    assert third["start_date"] == constraint("2026-04-04", original_text="4月4日出发")
    assert third["duration_days"] == constraint(3)
    assert third["budget"] == constraint(5000)


def test_coordinator_explicit_value_overwrites_confirmed_value():
    first, _ = run(
        "4月4日出发去杭州",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="上海",
            start_date="2026-04-04",
        ),
    )
    updated = coordinator_turn(
        "改成5月1日",
        TravelCoordination(intent="trip_plan", start_date="2026-05-01"),
        first["travel_request"],
    )["travel_request"]

    assert updated["start_date"] == constraint("2026-05-01")
    assert updated["destination"] == constraint("杭州")


def test_coordinator_inferred_value_waits_for_confirmation():
    inferred = {
        "value": "2026-04-04",
        "source": "model_inferred",
        "confirmation": "unconfirmed",
    }
    # 空缺项：推断值只补入，保持未确认。
    empty_base, _ = run(
        "从上海去杭州玩",
        TravelCoordination(intent="trip_plan", destination="杭州", origin="上海"),
    )
    filled = coordinator_turn(
        "清明节去",
        TravelCoordination(intent="trip_plan", start_date=inferred),
        empty_base["travel_request"],
    )["travel_request"]
    assert filled["start_date"] == constraint(
        "2026-04-04", "model_inferred", "unconfirmed"
    )

    # 已确认值：推断值不能覆盖，也不能冒充已确认。
    confirmed_base, _ = run(
        "4月4日出发去杭州",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="上海",
            start_date="2026-04-04",
        ),
    )
    kept = coordinator_turn(
        "大概是清明",
        TravelCoordination(intent="trip_plan", start_date=inferred),
        confirmed_base["travel_request"],
    )["travel_request"]
    assert kept["start_date"] == constraint("2026-04-04")


def test_coordinator_reset_clears_previous_conditions():
    first, _ = run(
        "从上海去杭州玩三天，预算5000",
        TravelCoordination(
            intent="trip_plan", destination="杭州", origin="上海",
            duration_days=3, budget=5000,
        ),
    )
    reset = coordinator_turn(
        "改去北京，从南京出发",
        TravelCoordination(
            intent="trip_plan", destination="北京", origin="南京", reset=True
        ),
        first["travel_request"],
    )["travel_request"]

    assert reset["destination"] == constraint("北京")
    assert reset["origin"] == constraint("南京")
    assert reset["duration_days"] == constraint(None, "none", "missing")
    assert reset["budget"] == constraint(None, "none", "missing")
