"""Reporter：汇总查询结果，按状态和错误类别播报并生成用户回复。"""

from __future__ import annotations

import json
from typing import Any, Callable

from app.prompts import load_prompt


class LLMReporter:
    """把工具结果交给模型写成自然语言回复。"""

    def __init__(self, model: Any):
        self._model = model
        self._prompt = load_prompt("reporter")

    def report(self, context: dict[str, Any]) -> str:
        response = self._model.invoke(
            [
                ("system", self._prompt),
                ("human", json.dumps(context, ensure_ascii=False)),
            ]
        )
        return response.text.strip()


def make_reporter(
    model: Any,
    *,
    trace: Callable[[str], None] | None = None,
):
    """创建 reporter 节点。

    `model` 是 ChatOpenAI，或实现了 `report(context)` 的适配器。
    """
    if model is None:
        raise ValueError("Reporter 需要传入模型：build_graph(create_model())。")
    extractor: Any = model if hasattr(model, "report") else LLMReporter(model)
    log = trace or (lambda _message: None)

    def reporter(state: dict[str, Any]) -> dict[str, Any]:
        results = state.get("tool_results") or []
        if not results:
            return {"final_report": "本次没有可用的查询结果。"}

        context = {
            "conversation": _conversation(state),
            "user_request": state.get("question") or "",
            "travel_request": state.get("travel_request"),
            "plan": state.get("plan"),
            "tool_results": results,
        }
        reply = extractor.report(context).strip() or "查询已完成，详情见下方状态。"
        status = "\n".join(_status_lines(results))
        log(f"reporter → {len(results)} 条查询结果")
        return {"final_report": f"{reply}\n\n查询状态：\n{status}"}

    return reporter


def _conversation(state: dict[str, Any]) -> list[str]:
    return [
        str(message.content)
        for message in state.get("messages") or []
        if getattr(message, "content", None)
    ][-6:]


def _status_lines(results: list[dict[str, Any]]) -> list[str]:
    labels = {
        "search_route": "路线",
        "recommend_places": "推荐",
        "search_attractions": "景点",
        "search_dining": "餐饮",
        "search_accommodations": "住宿",
    }
    lines = []
    for result in results:
        label = labels.get(result.get("tool"), "查询")
        query = result.get("query") or ""
        status = result.get("status")
        if status == "ok":
            detail = "成功"
        elif status == "empty":
            detail = "无结果"
        else:
            error = result.get("error") or {}
            code = error.get("code") or "internal_error"
            message = error.get("message") or "未知错误"
            retry = "，可稍后重试" if result.get("retryable") else ""
            detail = f"失败（{code}：{message}{retry}）"
        lines.append(f"- {label}「{query}」：{detail}")
    return lines
