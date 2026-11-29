"""pytest 共享替身与测试辅助函数（不访问网络）。"""

from __future__ import annotations

from app.graph.nodes.coordinator import make_coordinator
from app.schema import TravelCoordination, TravelPlan, initial_state

GRAPH_CONFIG = {"configurable": {"thread_id": "test"}}


class StubModel:
    """测试替身：返回预设的模型输出。"""

    def __init__(
        self,
        decision: TravelCoordination | None = None,
        plan_result: TravelPlan | None = None,
        report_result: str | None = None,
    ):
        self.decision = decision
        self.plan_result = plan_result
        self.report_result = report_result
        self.calls: list[str] = []
        self.known_calls: list[dict] = []
        self.plan_calls: list[dict] = []
        self.report_calls: list[dict] = []

    def coordinate(
        self, text: str, known: dict | None = None
    ) -> TravelCoordination:
        self.calls.append(text)
        self.known_calls.append(known or {})
        if self.decision is None:
            raise AssertionError("没有预设协调结果")
        return self.decision

    def plan(self, request: dict) -> TravelPlan:
        self.plan_calls.append(request)
        if self.plan_result is None:
            raise AssertionError("没有预设计划")
        return self.plan_result

    def report(self, context: dict) -> str:
        self.report_calls.append(context)
        if self.report_result is None:
            raise AssertionError("没有预设播报结果")
        return self.report_result


def run(text: str, decision: TravelCoordination):
    stub = StubModel(decision)
    updates = make_coordinator(stub, trace=lambda _message: None)(
        initial_state(text)
    )
    return updates, stub


def constraint(
    value: object,
    source: str = "user_explicit",
    confirmation: str = "confirmed",
    original_text: str | None = None,
) -> dict:
    return {
        "value": value,
        "source": source,
        "confirmation": confirmation,
        "original_text": original_text,
    }


def coordinator_turn(
    text: str, decision: TravelCoordination, known: dict | None = None
) -> dict:
    state: dict = {"question": text}
    if known is not None:
        state["travel_request"] = known
    return make_coordinator(StubModel(decision), trace=lambda _message: None)(state)


class StubTavily:
    """Tavily 客户端的替身。"""

    def __init__(self, response: dict):
        self.response = response
        self.queries: list[dict] = []

    def search(self, **kwargs):
        self.queries.append(kwargs)
        return self.response


class FakeResponse:
    """requests.Response 的最小替身。"""

    ok = True

    def __init__(self, payload: dict):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload
