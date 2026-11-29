"""Web 接口测试：注入替身图，不访问网络和真实模型。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import create_app
from app.graph import build_graph
from app.schema import PlanStep, TravelCoordination, TravelPlan

THREAD = "web-test"


class QueueModel:
    """按顺序返回预设协调结果和计划，记录每轮收到的已知条件。"""

    def __init__(self, decisions: list[TravelCoordination], plans: list[TravelPlan]):
        self.decisions = list(decisions)
        self.plans = list(plans)
        self.known_calls: list[dict] = []
        self.plan_calls: list[dict] = []

    def coordinate(self, text: str, known: dict | None = None) -> TravelCoordination:
        self.known_calls.append(known or {})
        return self.decisions.pop(0)

    def plan(self, context: dict) -> TravelPlan:
        self.plan_calls.append(context)
        return self.plans.pop(0)


def _confirmed(value: object) -> dict:
    return {"value": value, "source": "user_explicit", "confirmation": "confirmed"}


def _ask(question: str) -> TravelPlan:
    return TravelPlan(steps=[PlanStep(action="ask_user", question=question)])


def _client(model: object) -> TestClient:
    return TestClient(create_app(build_graph(model, trace=None)))


def test_health_without_config(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    client = TestClient(create_app())

    body = client.get("/api/health").json()

    assert body == {"ready": False, "missing": ["OPENAI_API_KEY", "OPENAI_MODEL"]}
    assert client.post("/api/chat", json={"message": "你好"}).status_code == 503


def test_chat_asks_for_missing_conditions():
    model = QueueModel(
        decisions=[
            TravelCoordination(
                intent="trip_plan",
                destination=_confirmed("杭州"),
                origin=_confirmed("上海"),
            )
        ],
        plans=[_ask("还需要：出发日期、旅行天数、预算。")],
    )
    client = _client(model)

    response = client.post(
        "/api/chat", json={"message": "从上海去杭州玩", "thread_id": THREAD}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["kind"] == "ask_user"
    assert body["final_report"] == "还需要：出发日期、旅行天数、预算。"
    assert body["tool_results"] == []
    assert body["travel_request"]["destination"]["value"] == "杭州"
    assert body["travel_request"]["destination"]["confirmation"] == "confirmed"
    assert body["plan"]["steps"][0]["action"] == "ask_user"


def test_chat_keeps_thread_conditions():
    model = QueueModel(
        decisions=[
            TravelCoordination(
                intent="trip_plan",
                destination=_confirmed("杭州"),
                origin=_confirmed("上海"),
            ),
            TravelCoordination(intent="trip_plan", duration_days=_confirmed(3)),
        ],
        plans=[
            _ask("还需要：出发日期、旅行天数、预算。"),
            _ask("还需要：出发日期、预算。"),
        ],
    )
    client = _client(model)

    client.post("/api/chat", json={"message": "从上海去杭州玩", "thread_id": THREAD})
    second = client.post("/api/chat", json={"message": "三天", "thread_id": THREAD})

    assert second.status_code == 200
    # 第二轮协调器拿到了上一轮的条件，合并后保留目的地。
    assert model.known_calls[1]["destination"]["value"] == "杭州"
    assert second.json()["travel_request"]["duration_days"]["value"] == 3


def test_chat_error_hides_secret(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret-value")

    class Boom:
        def coordinate(self, text: str, known: dict | None = None):
            raise RuntimeError("upstream failed: sk-test-secret-value")

        def plan(self, context: dict):
            raise AssertionError("不应进入规划器")

        def report(self, context: dict):
            raise AssertionError("不应进入播报器")

    client = _client(Boom())

    response = client.post("/api/chat", json={"message": "从上海去杭州"})

    assert response.status_code == 502
    assert response.json()["ok"] is False
    assert "sk-test-secret-value" not in response.text


def test_chat_rejects_blank_message():
    client = TestClient(create_app())

    assert client.post("/api/chat", json={"message": "   "}).status_code == 400


def test_serves_frontend():
    client = TestClient(create_app())

    response = client.get("/")

    assert response.status_code == 200
    assert "行迹" in response.text
