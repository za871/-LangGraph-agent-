"""Reporter：状态行、错误代码与无结果播报。"""

from __future__ import annotations

from app.graph.nodes.reporter import make_reporter
from app.schema import ToolError, ToolResult
from conftest import StubModel


def test_reporter_marks_status_and_uses_results():
    results = [
        ToolResult(
            tool="search_attractions",
            status="ok",
            query="杭州",
            result={"city": "杭州", "items": [{"name": "西湖"}]},
        ).model_dump(),
        ToolResult(
            tool="search_route",
            status="error",
            query="上海→杭州",
            error=ToolError(code="provider_error", message="高德接口错误"),
            retryable=True,
        ).model_dump(),
        ToolResult(tool="search_route", status="empty", query="杭州→南京").model_dump(),
    ]
    model = StubModel(report_result="西湖位于浙江省杭州市西湖区。")
    updates = make_reporter(model, trace=lambda _message: None)(
        {
            "question": "从上海去杭州玩",
            "travel_request": {"intent": "trip_plan"},
            "plan": {"steps": []},
            "tool_results": results,
        }
    )

    report = updates["final_report"]
    assert report.startswith("西湖位于浙江省杭州市西湖区。")
    assert "查询状态" in report
    assert "景点「杭州」：成功" in report
    assert "路线「上海→杭州」：失败（provider_error：高德接口错误，可稍后重试）" in report
    assert "路线「杭州→南京」：无结果" in report
    assert model.report_calls[0]["tool_results"] == results


def test_reporter_without_results():
    model = StubModel()
    updates = make_reporter(model, trace=lambda _message: None)({"question": "从上海去杭州"})
    assert "没有可用的查询结果" in updates["final_report"]
    assert model.report_calls == []


def test_reporter_labels_category_searches():
    results = [
        ToolResult(
            tool="search_attractions", status="ok", query="杭州",
            result={"city": "杭州", "items": [{"name": "西湖"}]},
        ).model_dump(),
        ToolResult(tool="search_dining", status="empty", query="杭州").model_dump(),
        ToolResult(
            tool="search_accommodations", status="error", query="杭州",
            error=ToolError(code="provider_error", message="接口超时"),
            retryable=True,
        ).model_dump(),
    ]
    model = StubModel(report_result="景点见下。")
    report = make_reporter(model, trace=lambda _message: None)(
        {"question": "杭州景点美食住宿", "tool_results": results}
    )["final_report"]

    assert "景点「杭州」：成功" in report
    assert "餐饮「杭州」：无结果" in report
    assert "住宿「杭州」：失败（provider_error：接口超时，可稍后重试）" in report


def test_reporter_renders_unsupported_mode():
    results = [
        ToolResult(
            tool="search_route", status="error", query="上海→杭州",
            error=ToolError(
                code="unsupported_mode", message="暂不支持火车/航班路线查询。"
            ),
        ).model_dump()
    ]
    report = make_reporter(
        StubModel(report_result="该交通方式暂不支持。"), trace=lambda _message: None
    )({"question": "坐高铁去杭州", "tool_results": results})["final_report"]

    assert "路线「上海→杭州」：失败（unsupported_mode：暂不支持火车/航班路线查询。）" in report
