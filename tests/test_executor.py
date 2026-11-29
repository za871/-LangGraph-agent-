"""Executor：参数组装、uses 校验、错误分类与逐步骤执行。"""

from __future__ import annotations

from app.graph.nodes.executor import make_executor
from app.schema import (
    AccommodationItem,
    AccommodationSearchResult,
    Attraction,
    AttractionItem,
    AttractionSearchResult,
    DiningItem,
    DiningSearchResult,
)
from app.tools import RouteInfo


def _route(origin, destination, mode):
    return RouteInfo(
        origin=origin,
        destination=destination,
        mode=mode,
        distance_m=1000,
        duration_s=None if mode == "bus" else 600,
        summary="途经沪昆高速",
    )


def test_executor_runs_plan_steps():
    calls = []

    def fake_route(origin, destination, mode):
        calls.append((origin, destination, mode))
        return _route(origin, destination, mode)

    def fake_attractions(city, keyword, limit):
        return AttractionSearchResult(
            city=city, items=[AttractionItem(name="西湖", rating=4.7)]
        )

    node = make_executor(
        attraction_lookup=fake_attractions, route_lookup=fake_route
    )
    updates = node(
        {
            "plan": {
                "steps": [
                    {"action": "search_attractions", "query": "西湖"},
                    {"action": "search_route", "query": "上海到杭州路线"},
                ]
            },
            "travel_request": {
                "origin": "上海",
                "destination": "杭州",
                "transport_preference": ["car"],
            },
        }
    )

    results = updates["tool_results"]
    assert [result["tool"] for result in results] == [
        "search_attractions", "search_route",
    ]
    assert [result["status"] for result in results] == ["ok", "ok"]
    assert results[0]["result"]["items"][0]["name"] == "西湖"
    assert results[1]["result"]["distance_m"] == 1000
    assert calls == [("上海", "杭州", "driving")]


def test_executor_maps_bus_and_rejects_train():
    call_modes = []

    def route(origin, destination, mode):
        call_modes.append(mode)
        return _route(origin, destination, mode)

    node = make_executor(route_lookup=route)
    request = {
        "origin": "上海",
        "destination": "杭州",
        "transport_preference": ["bus"],
    }
    bus = node(
        {
            "plan": {"steps": [{"action": "search_route", "query": "上海到杭州"}]},
            "travel_request": request,
        }
    )["tool_results"][0]
    assert bus["status"] == "ok"
    assert call_modes == ["bus"]

    train = node(
        {
            "plan": {"steps": [{"action": "search_route", "query": "上海到杭州高铁"}]},
            "travel_request": {**request, "transport_preference": ["train"]},
        }
    )["tool_results"][0]
    assert train["status"] == "error"
    assert train["error"]["code"] == "unsupported_mode"
    assert "火车/航班" in train["error"]["message"]
    assert train["retryable"] is False
    assert call_modes == ["bus"]


def test_executor_blocks_unconfirmed_uses():
    calls = []

    def fake_route(origin, destination, mode):
        calls.append((origin, destination, mode))
        return _route(origin, destination, mode)

    node = make_executor(route_lookup=fake_route)
    result = node(
        {
            "plan": {"steps": [{"action": "search_route", "uses": ["origin"]}]},
            "travel_request": {
                "origin": {
                    "value": "上海",
                    "source": "model_inferred",
                    "confirmation": "unconfirmed",
                },
                "destination": "杭州",
                "transport_preference": ["car"],
            },
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"]["code"] == "missing_parameter"
    assert "origin" in result["error"]["message"]
    assert result["retryable"] is False
    assert calls == []


def test_executor_runs_with_confirmed_uses():
    calls = []

    def fake_route(origin, destination, mode):
        calls.append((origin, destination, mode))
        return _route(origin, destination, mode)

    node = make_executor(route_lookup=fake_route)
    result = node(
        {
            "plan": {
                "steps": [
                    {"action": "search_route", "uses": ["origin", "destination"]}
                ]
            },
            "travel_request": {
                "origin": {
                    "value": "上海",
                    "source": "user_explicit",
                    "confirmation": "confirmed",
                },
                "destination": "杭州",
                "transport_preference": ["car"],
            },
        }
    )["tool_results"][0]

    assert result["status"] == "ok"
    assert calls == [("上海", "杭州", "driving")]


def test_executor_classifies_provider_error_and_does_not_retry():
    calls = []

    def fail(city, keyword, limit):
        calls.append((city, keyword))
        raise RuntimeError("工具超时")

    node = make_executor(dining_lookup=fail)
    result = node(
        {
            "plan": {"steps": [{"action": "search_dining", "query": "杭州餐饮"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"] == {"code": "provider_error", "message": "工具超时"}
    assert result["retryable"] is True
    assert result["result"] is None
    # 同一个计划步骤只执行一次，不因失败再兜底重查。
    assert calls == [("杭州", None)]


def test_executor_classifies_parameter_error():
    def fail(_city, _keyword, _limit):
        raise ValueError("地点名称不能为空。")

    node = make_executor(attraction_lookup=fail)
    result = node(
        {
            "plan": {"steps": [{"action": "search_attractions", "query": "杭州景点"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"]["code"] == "parameter_error"
    assert result["retryable"] is False


def test_executor_classifies_internal_error():
    def fail(_city, _keyword, _limit):
        raise RuntimeError("未配置 TAVILY_API_KEY：请在项目 .env 中填写。")

    node = make_executor(attraction_lookup=fail)
    result = node(
        {
            "plan": {"steps": [{"action": "search_attractions", "query": "杭州景点"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["error"]["code"] == "internal_error"
    assert result["retryable"] is False


def test_executor_marks_empty_result_not_error():
    node = make_executor(
        attraction_lookup=lambda city, keyword, limit: AttractionSearchResult(city=city)
    )
    result = node(
        {
            "plan": {"steps": [{"action": "search_attractions", "query": "杭州景点"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["status"] == "empty"
    assert result["error"] is None
    assert result["retryable"] is False
    assert result["result"] == {"city": "杭州", "items": []}


def test_executor_skips_route_without_mode():
    calls = []
    node = make_executor(route_lookup=lambda *args: calls.append(args))
    result = node(
        {
            "plan": {"steps": [{"action": "search_route", "query": "上海到杭州高铁"}]},
            "travel_request": {
                "origin": "上海", "destination": "杭州",
                "transport_preference": ["train"],
            },
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"]["code"] == "unsupported_mode"
    assert calls == []


def test_executor_ignores_unknown_actions():
    node = make_executor()
    results = node(
        {
            "plan": {"steps": [{"action": "ask_user", "query": "", "question": "几天？"}]},
            "travel_request": {"destination": "杭州", "intent": "destination_info"},
        }
    )["tool_results"]

    assert results == []


def test_executor_recommends_attractions():
    def fake(city, limit):
        assert city == "北京"
        assert limit == 5
        return [Attraction(name="故宫", rating=4.8, level="5A")]

    node = make_executor(recommend_lookup=fake)
    result = node(
        {
            "plan": {"steps": [{"action": "recommend_places", "query": "北京景点推荐"}]},
            "travel_request": {"intent": "recommend_attractions", "destination": "北京"},
        }
    )["tool_results"][0]

    assert result["tool"] == "recommend_places"
    assert result["status"] == "ok"
    assert result["result"]["city"] == "北京"
    assert result["result"]["items"][0]["name"] == "故宫"


def test_executor_searches_three_categories():
    seen = []

    def fake_attractions(city, keyword, limit):
        seen.append(("attractions", city, keyword, limit))
        return AttractionSearchResult(
            city=city, items=[AttractionItem(name="西湖", rating=4.7)]
        )

    def fake_dining(city, keyword, limit):
        seen.append(("dining", city, keyword, limit))
        return DiningSearchResult(
            city=city, items=[DiningItem(name="楼外楼", cuisine="本帮江浙菜")]
        )

    def fake_stays(city, keyword, limit):
        seen.append(("accommodations", city, keyword, limit))
        return AccommodationSearchResult(
            city=city, items=[AccommodationItem(name="某酒店")]
        )

    node = make_executor(
        attraction_lookup=fake_attractions,
        dining_lookup=fake_dining,
        accommodation_lookup=fake_stays,
    )
    results = node(
        {
            "plan": {
                "steps": [
                    {"action": "search_attractions", "query": "杭州景点"},
                    {"action": "search_dining", "query": "杭州餐饮"},
                    {"action": "search_accommodations", "query": "杭州住宿"},
                ]
            },
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"]

    assert [result["tool"] for result in results] == [
        "search_attractions", "search_dining", "search_accommodations",
    ]
    assert [result["status"] for result in results] == ["ok", "ok", "ok"]
    assert results[0]["result"]["items"][0]["name"] == "西湖"
    assert results[1]["result"]["items"][0]["cuisine"] == "本帮江浙菜"
    assert results[2]["result"]["items"][0]["name"] == "某酒店"
    assert seen == [
        ("attractions", "杭州", None, 10),
        ("dining", "杭州", None, 10),
        ("accommodations", "杭州", None, 10),
    ]


def test_executor_keeps_other_categories_when_one_fails():
    def fail(*_args):
        raise RuntimeError("餐饮接口超时")

    node = make_executor(
        attraction_lookup=lambda city, keyword, limit: AttractionSearchResult(
            city=city, items=[AttractionItem(name="西湖")]
        ),
        dining_lookup=fail,
        accommodation_lookup=lambda city, keyword, limit: AccommodationSearchResult(
            city=city, items=[AccommodationItem(name="某酒店")]
        ),
    )
    results = node(
        {
            "plan": {
                "steps": [
                    {"action": "search_attractions", "query": "杭州景点"},
                    {"action": "search_dining", "query": "杭州餐饮"},
                    {"action": "search_accommodations", "query": "杭州住宿"},
                ]
            },
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"]

    assert [result["status"] for result in results] == ["ok", "error", "ok"]
    assert results[1]["error"] == {"code": "provider_error", "message": "餐饮接口超时"}
    assert results[1]["retryable"] is True
    assert results[2]["result"]["items"][0]["name"] == "某酒店"


def test_executor_marks_empty_category_search():
    node = make_executor(
        attraction_lookup=lambda city, keyword, limit: AttractionSearchResult(city=city)
    )
    result = node(
        {
            "plan": {"steps": [{"action": "search_attractions", "query": "杭州景点"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["tool"] == "search_attractions"
    assert result["status"] == "empty"
    assert result["result"] == {"city": "杭州", "items": []}


def test_executor_extracts_keyword_from_query():
    seen = []

    def fake_dining(city, keyword, limit):
        seen.append((city, keyword))
        return DiningSearchResult(city=city)

    node = make_executor(dining_lookup=fake_dining)
    node(
        {
            "plan": {"steps": [{"action": "search_dining", "query": "杭州本帮菜"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )
    node(
        {
            "plan": {"steps": [{"action": "search_dining", "query": "杭州三日游必去"}]},
            "travel_request": {"intent": "destination_info", "destination": "杭州"},
        }
    )

    assert seen == [("杭州", "本帮菜"), ("杭州", None)]


def test_executor_search_requires_destination():
    called = []
    node = make_executor(
        dining_lookup=lambda city, keyword, limit: called.append(city)
        or DiningSearchResult(city=city)
    )
    result = node(
        {
            "plan": {"steps": [{"action": "search_dining", "query": "杭州餐饮"}]},
            "travel_request": {"intent": "destination_info"},
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"]["code"] == "missing_parameter"
    assert "目的地城市" in result["error"]["message"]
    assert result["retryable"] is False
    assert called == []


def test_executor_missing_route_params():
    called = []
    node = make_executor(route_lookup=lambda *args: called.append(args))
    result = node(
        {
            "plan": {"steps": [{"action": "search_route"}]},
            "travel_request": {"intent": "trip_plan", "destination": "杭州"},
        }
    )["tool_results"][0]

    assert result["status"] == "error"
    assert result["error"]["code"] == "missing_parameter"
    assert result["retryable"] is False
    assert called == []


def test_executor_assembles_params_from_request():
    calls = []

    def fake_route(origin, destination, mode):
        calls.append(("route", origin, destination, mode))
        return _route(origin, destination, mode)

    def fake_dining(city, keyword, limit):
        calls.append(("dining", city, keyword, limit))
        return DiningSearchResult(city=city, items=[DiningItem(name="楼外楼")])

    node = make_executor(route_lookup=fake_route, dining_lookup=fake_dining)
    results = node(
        {
            "plan": {
                "steps": [
                    {"action": "search_route"},
                    {"action": "search_dining"},
                ]
            },
            "travel_request": {
                "intent": "trip_plan", "origin": "上海", "destination": "杭州",
                "transport_preference": ["bus"],
            },
        }
    )["tool_results"]

    assert [result["status"] for result in results] == ["ok", "ok"]
    assert calls == [
        ("route", "上海", "杭州", "bus"),
        ("dining", "杭州", None, 10),
    ]
    assert results[1]["query"] == "杭州"
