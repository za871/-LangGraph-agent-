"""Coordinator：判断意图、抽取目的地/出发地/交通偏好，并做一次请求校验。"""

from __future__ import annotations

import json
from typing import Any, Callable

from pydantic import ValidationError

from app.constraints import merge_request
from app.prompts import load_prompt
from app.schema import PLANNING_INTENTS, TravelCoordination, TravelRequest


class LLMCoordinator:
    """把模型的结构化输出适配成 `coordinate(text, known)`。"""

    def __init__(self, model: Any):
        self._chain = model.with_structured_output(
            TravelCoordination, method="function_calling"
        )
        self._prompt = load_prompt("coordinator")

    def coordinate(
        self, text: str, known: dict[str, Any] | None = None
    ) -> TravelCoordination:
        payload = {"user_request": text, "known_request": known or {}}
        return self._chain.invoke(
            [
                ("system", self._prompt),
                ("human", json.dumps(payload, ensure_ascii=False)),
            ]
        )


def make_coordinator(
    model: Any,
    *,
    trace: Callable[[str], None] | None = None,
):
    """创建 coordinator 节点。

    `model` 是 ChatOpenAI，或实现了 `coordinate(text)` 的适配器。
    """
    if model is None:
        raise ValueError("Coordinator 需要传入模型：build_graph(create_model())。")
    extractor: Any = model if hasattr(model, "coordinate") else LLMCoordinator(model)
    log = trace or (lambda _message: None)

    def coordinator(state: dict[str, Any]) -> dict[str, Any]:
        question = (state.get("question") or "").strip()
        if not question:
            return {"final_report": "请输入旅行需求，例如：从上海去杭州玩三天，想坐高铁。"}

        known = state.get("travel_request") or {}
        if hasattr(known, "model_dump"):
            known = known.model_dump()

        decision = extractor.coordinate(question, known)

        if decision.intent not in PLANNING_INTENTS:
            return {"final_report": decision.reply or "请说明你想去哪里、从哪出发。"}

        # 合并本轮条件补丁；reset=true 表示这是全新行程。
        merged = merge_request(known, decision, reset=decision.reset)
        try:
            request = TravelRequest(**merged)
        except ValidationError:
            # 只有行程和交通需要出发地，其余意图缺的是目的地。
            fallback = (
                "请补充目的地和出发地。"
                if decision.intent in {"trip_plan", "transport"}
                else "请补充目的地。"
            )
            return {"final_report": decision.reply or fallback}

        log(
            f"coordinator → {request.intent} | "
            f"{request.origin.value} → {request.destination.value}"
        )
        return {
            "final_report": "",
            "plan": None,
            "tool_results": [],
            "travel_request": request.model_dump(),
        }

    return coordinator
