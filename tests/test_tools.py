"""外部工具：地点、路线、分类搜索与景点推荐（HTTP/客户端均被替换）。"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from app.tools import (
    lookup_place,
    lookup_route,
    recommend_attractions,
    search_accommodations,
    search_attractions,
    search_dining,
)
from conftest import FakeResponse, StubTavily


# ---------------------------------------------------------------------------
# 地点查询（Tavily）
# ---------------------------------------------------------------------------


def test_place_tool_returns_name_and_address():
    client = StubTavily(
        {
            "results": [
                {
                    "title": "西湖 - 百度百科",
                    "url": "https://baike.baidu.com/item/西湖",
                    "content": "地址：浙江省杭州市西湖区龙井路1号。",
                }
            ],
        }
    )
    info = lookup_place("西湖", client=client)
    assert info.name == "西湖"
    assert info.address == "浙江省杭州市西湖区龙井路1号"
    assert info.source == "https://baike.baidu.com/item/西湖"
    assert client.queries[0]["query"] == "西湖 地址"
    assert client.queries[0]["search_depth"] == "basic"
    assert client.queries[0]["max_results"] == 3


def test_place_tool_returns_none_when_missing():
    client = StubTavily({"results": []})
    info = lookup_place("某不存在的地点", client=client)
    assert info.name == "某不存在的地点"
    assert info.address is None


def test_place_tool_cleans_seo_title():
    client = StubTavily(
        {
            "results": [
                {
                    "title": "杭州西湖风景名胜区游玩攻略简介,杭州西湖门票/地址",
                    "url": "https://example.com",
                    "content": "地址：浙江省杭州市西湖区龙井路1号。",
                },
                {
                    "title": "杭州西湖风景名胜区 - 百度百科",
                    "url": "https://baike.baidu.com/item/杭州西湖风景名胜区",
                    "content": "",
                },
            ],
        }
    )
    info = lookup_place("杭州西湖", client=client)
    assert info.name == "杭州西湖风景名胜区"


def test_place_tool_rejects_empty_name():
    with pytest.raises(ValueError) as exc:
        lookup_place("  ", client=StubTavily({}))
    assert "不能为空" in str(exc.value)


# ---------------------------------------------------------------------------
# 路线查询（高德）
# ---------------------------------------------------------------------------


def test_route_tool_geocodes_names_and_plans_driving():
    def fake_get(url, params=None, timeout=None):
        if "geocode/geo" in url:
            locations = {
                "上海": ("121.4737,31.2304", "021"),
                "杭州": ("120.1551,30.2741", "0571"),
            }
            location, citycode = locations[params["address"]]
            return FakeResponse(
                {
                    "status": "1",
                    "geocodes": [{"location": location, "citycode": citycode}],
                }
            )
        return FakeResponse(
            {
                "status": "1",
                "route": {
                    "paths": [
                        {
                            "distance": "180000",
                            "duration": "7200",
                            "steps": [
                                {
                                    "instruction": "沿沪昆高速行驶",
                                    "road": "沪昆高速",
                                    "distance": "170000",
                                },
                                {
                                    "instruction": "进入环城北路",
                                    "road": "环城北路",
                                    "distance": "10000",
                                },
                            ],
                        }
                    ]
                },
            }
        )

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        info = lookup_route("上海", "杭州", "driving")

    assert info.distance_m == 180000
    assert info.duration_s == 7200
    assert info.summary == "途经沪昆高速、环城北路"
    assert info.mode == "driving"


def test_route_tool_skips_geocode_for_coordinates():
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params))
        return FakeResponse(
            {
                "status": "1",
                "route": {
                    "paths": [
                        {
                            "distance": "1200",
                            "duration": "600",
                            "steps": [{"instruction": "沿文一路步行"}],
                        }
                    ]
                },
            }
        )

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        info = lookup_route("120.1000,30.2000", "120.2000,30.3000", "driving")

    assert len(calls) == 1
    assert info.mode == "driving"
    assert info.distance_m == 1200


def test_route_tool_bus_uses_distance_without_duration():
    def fake_get(url, params=None, timeout=None):
        return FakeResponse(
            {
                "status": "1",
                "route": {
                    "paths": [
                        {
                            "distance": "180000",
                            "duration": "7200",
                            "steps": [
                                {
                                    "instruction": "沿沪昆高速行驶",
                                    "road": "沪昆高速",
                                    "distance": "180000",
                                }
                            ],
                        }
                    ]
                },
            }
        )

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        info = lookup_route("120.1000,30.2000", "120.2000,30.3000", "bus")

    assert info.mode == "bus"
    assert info.distance_m == 180000
    assert info.duration_s is None
    assert info.summary == "途经沪昆高速"


def test_route_tool_falls_back_to_poi():
    def fake_get(url, params=None, timeout=None):
        if "geocode/geo" in url:
            return FakeResponse({"status": "1", "geocodes": []})
        if "place/text" in url:
            return FakeResponse(
                {
                    "status": "1",
                    "pois": [
                        {
                            "name": "某个景点",
                            "address": "南山路1号",
                            "location": "120.1000,30.2000",
                            "citycode": "0571",
                        }
                    ],
                }
            )
        return FakeResponse(
            {
                "status": "1",
                "route": {
                    "paths": [
                        {
                            "distance": "1000",
                            "duration": "600",
                            "steps": [{"instruction": "沿南山路行驶", "road": "南山路"}],
                        }
                    ]
                },
            }
        )

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        info = lookup_route("某个景点", "120.2000,30.3000", "driving")

    assert info.distance_m == 1000
    assert info.summary == "途经南山路"


def test_route_tool_reports_amap_error():
    def fake_get(url, params=None, timeout=None):
        return FakeResponse({"status": "0", "info": "INVALID_USER_KEY"})

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        with pytest.raises(RuntimeError) as exc:
            lookup_route("120.1,30.2", "120.2,30.3", "driving")
    assert "INVALID_USER_KEY" in str(exc.value)


def test_route_tool_rejects_unrelated_geocode():
    def fake_get(url, params=None, timeout=None):
        if "geocode/geo" in url:
            return FakeResponse(
                {
                    "status": "1",
                    "geocodes": [
                        {
                            "location": "114.886989,42.209460",
                            "formatted_address": "内蒙古自治区锡林郭勒盟正镶白旗星耀镇",
                        }
                    ],
                }
            )
        if "place/text" in url:
            return FakeResponse(
                {
                    "status": "1",
                    "pois": [{"name": "不存驿站", "location": "116.488398,39.897831"}],
                }
            )
        raise AssertionError("不应继续请求路线")

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        with pytest.raises(RuntimeError) as exc:
            lookup_route("不存在的地名xyz", "120.2,30.3", "driving")
    assert "无法解析地点" in str(exc.value)


def test_route_tool_rejects_unknown_mode():
    with pytest.raises(ValueError) as exc:
        lookup_route("上海", "杭州", "teleport")
    assert "不支持的出行方式" in str(exc.value)


# ---------------------------------------------------------------------------
# 景点推荐（高德 POI + Tavily 介绍）
# ---------------------------------------------------------------------------


def _poi(name, rating="", *, typecode="110000", tag="", cost=None):
    return {
        "name": name,
        "address": f"{name}地址",
        "typecode": typecode,
        "tag": tag,
        "biz_ext": {"rating": rating, "cost": cost or []},
    }


def _fake_attractions(url, params=None, timeout=None):
    return FakeResponse(
        {
            "status": "1",
            "pois": [
                _poi("西湖", "4.7", tag="5A景区"),
                _poi("灵隐寺", "4.6"),
                _poi("西溪湿地", "4.5", tag="5A景区"),
                _poi("宋城", "4.4"),
                _poi("雷峰塔", "4.3"),
                _poi("千岛湖", "4.2"),
                _poi("西湖停车场", "4.9", tag="5A景区"),
                _poi("西湖", "4.9"),
                _poi("某酒店", "4.9", typecode="100000"),
            ],
        }
    )


def test_recommend_tool_ranks_and_filters():
    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", _fake_attractions
    ), patch("app.tools.recommend._intro_client", lambda: None):
        items = recommend_attractions("杭州", 5)

    assert [item.name for item in items] == [
        "西湖", "西溪湿地", "灵隐寺", "宋城", "雷峰塔",
    ]
    assert items[0].level == "5A"
    assert items[0].rating == 4.7
    assert items[0].score == 5.5
    assert items[0].address == "西湖地址"
    assert items[0].intro is None


def test_recommend_tool_fills_intros():
    client = StubTavily(
        {
            "results": [
                {
                    "url": "https://example.com/xihu",
                    "content": "西湖是杭州的名片。",
                }
            ]
        }
    )
    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", _fake_attractions
    ):
        items = recommend_attractions("杭州", 2, intro_client=client)

    assert [item.name for item in items] == ["西湖", "西溪湿地"]
    assert items[0].intro == "西湖是杭州的名片。"
    assert items[0].source == "https://example.com/xihu"
    assert client.queries[0]["query"] == "杭州西湖 景点介绍"


def test_recommend_tool_returns_empty_without_pois():
    def fake_get(url, params=None, timeout=None):
        return FakeResponse({"status": "1", "pois": []})

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ), patch("app.tools.recommend._intro_client", lambda: None):
        assert recommend_attractions("某城") == []


# ---------------------------------------------------------------------------
# 分类搜索（景点 / 餐饮 / 住宿）
# ---------------------------------------------------------------------------


def _categorized_pois(url, params=None, timeout=None):
    return FakeResponse(
        {
            "status": "1",
            "pois": [
                {
                    "name": "西湖", "address": "西湖区", "typecode": "110000",
                    "tag": "5A景区", "biz_ext": {"rating": "4.7", "cost": []},
                },
                {"name": "西湖停车场", "typecode": "110000", "biz_ext": {}},
                {
                    "name": "楼外楼", "address": "孤山路", "typecode": "050100",
                    "tag": "本帮江浙菜", "biz_ext": {"rating": "4.6", "cost": "150"},
                },
                {"name": "某外卖", "typecode": "050000", "biz_ext": {}},
                {
                    "name": "某酒店", "address": "上城区", "typecode": "100000",
                    "tag": "五星级酒店", "biz_ext": {"rating": "4.8", "cost": "680"},
                },
                {"name": "某房产中介", "typecode": "100000", "biz_ext": {}},
            ],
        }
    )


def test_place_search_tools_filter_categories():
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(params)
        return _categorized_pois(url, params, timeout)

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        attractions = search_attractions("杭州")
        dining = search_dining("杭州", "本帮菜", 5)
        stays = search_accommodations("杭州")

    assert attractions.city == "杭州"
    assert [item.name for item in attractions.items] == ["西湖"]
    assert attractions.items[0].category == "5A景区"
    assert attractions.items[0].rating == 4.7

    assert [item.name for item in dining.items] == ["楼外楼"]
    assert dining.items[0].cuisine == "本帮江浙菜"
    assert dining.items[0].rating == 4.6
    assert dining.items[0].price_level == "人均150元"

    assert [item.name for item in stays.items] == ["某酒店"]
    assert stays.items[0].accommodation_type == "五星级酒店"
    assert stays.items[0].price_level == "参考价680元"

    assert calls[0]["keywords"] == "景点"
    assert calls[0]["types"] == "110000"
    assert calls[1]["keywords"] == "本帮菜"
    assert calls[1]["types"] == "050000"
    assert calls[2]["keywords"] == "酒店"
    assert calls[2]["types"] == "100000"


def test_dining_uses_type_as_cuisine():
    def fake_get(url, params=None, timeout=None):
        return FakeResponse(
            {
                "status": "1",
                "pois": [
                    {
                        "name": "楼外楼",
                        "address": "孤山路",
                        "typecode": "050100",
                        "type": "餐饮服务;中餐厅;江浙菜",
                        "tag": "西湖醋鱼,东坡肉,龙井虾仁",
                        "biz_ext": {"rating": "4.6", "cost": "150"},
                    }
                ],
            }
        )

    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get", fake_get
    ):
        result = search_dining("杭州", "楼外楼", 3)

    assert result.items[0].cuisine == "江浙菜"


def test_place_search_tools_rejects_empty_city():
    for search in (search_attractions, search_dining, search_accommodations):
        with pytest.raises(ValueError) as exc:
            search("  ")
        assert "城市不能为空" in str(exc.value)


def test_place_search_tools_return_empty_without_pois():
    with patch.dict(os.environ, {"AMAP_API_KEY": "test"}), patch(
        "app.tools.amap.requests.get",
        lambda *args, **kwargs: FakeResponse({"status": "1", "pois": []}),
    ):
        result = search_dining("杭州")

    assert result.city == "杭州"
    assert result.items == []
