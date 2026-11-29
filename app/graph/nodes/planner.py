"""Planner：根据旅行请求决定查地点、查路线，还是先追问。"""

from __future__ import annotations

import json
from typing import Any, Callable

from pydantic import ValidationError

from app.prompts import load_prompt
from app.schema import TravelPlan


class LLMPlanner:
    """把模型的结构化输出适配成 `plan(context)`。"""

    def __init__(self, model: Any):
        self._chain = model.with_structured_output(
            TravelPlan, method="function_calling"
        )
        self._prompt = load_prompt("planner")

    def plan(self, context: dict[str, Any]) -> TravelPlan:
        return self._chain.invoke(
            [
                ("system", self._prompt),
                ("human", json.dumps(context, ensure_ascii=False)),
            ]
        )


def make_planner(
    model: Any,
    *,
    trace: Callable[[str], None] | None = None,
):
    """创建 planner 节点。

    `model` 是 ChatOpenAI，或实现了 `plan(context)` 的适配器。
    """
    if model is None:
        raise ValueError("Planner 需要传入模型：build_graph(create_model())。")
    extractor: Any = model if hasattr(model, "plan") else LLMPlanner(model)
    log = trace or (lambda _message: None)

    def planner(state: dict[str, Any]) -> dict[str, Any]:
        request = state.get("travel_request")
        if not request:
            return {"final_report": "请先提供目的地和出发地。"}

        # Planner 需要原话和最近对话判断“天数/日期/预算”等信息是否足够。
        context = {
            "conversation": _conversation(state),
            "user_request": state.get("question") or "",
            "travel_request": request,
        }
        # 执行前先校验计划；无效计划直接返回明确错误，不交给执行器猜。
        try:
            plan = TravelPlan.model_validate(extractor.plan(context))
        except ValidationError as exc:
            detail = _plan_error(exc)
            log(f"planner → 计划无效：{detail}")
            return {"final_report": f"计划无效：{detail}"}

        if len(plan.steps) == 1 and plan.steps[0].action == "ask_user":
            question = plan.steps[0].question
            log(f"planner → ask_user: {question}")
            return {"plan": plan.model_dump(), "final_report": question}

        log("planner → " + "，".join(f"{s.action}: {s.query}" for s in plan.steps))
        return {"plan": plan.model_dump()}

    return planner


def _conversation(state: dict[str, Any]) -> list[str]:
    return [
        str(message.content)
        for message in state.get("messages") or []
        if getattr(message, "content", None)
    ][-6:]


def _plan_error(exc: ValidationError) -> str:
    errors = exc.errors()
    if errors:
        return str(errors[0].get("msg") or "计划格式不正确。")
    return "计划格式不正确。"
