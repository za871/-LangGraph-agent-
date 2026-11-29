"""旅行规划契约与图状态。"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, field_validator, model_validator

QueryIntent = Literal[
    "trip_plan", "transport", "destination_info", "recommend_attractions",
    "chitchat", "other",
]
TransportMode = Literal["train", "flight", "bus", "car"]
PLANNING_INTENTS = frozenset({
    "trip_plan", "transport", "destination_info", "recommend_attractions",
})
PlanAction = Literal[
    "search_attractions", "search_dining", "search_accommodations",
    "search_route", "recommend_places",
    "ask_user",
]
ConstraintSource = Literal["user_explicit", "model_inferred", "none"]
ConstraintConfirmation = Literal["confirmed", "unconfirmed", "missing"]
# 行程条件字段：统一保存值、来源和确认状态。
CONDITION_FIELDS = (
    "destination", "origin", "start_date", "end_date", "duration_days", "budget",
)


def _as_constraint(value: Any) -> Any:
    """把裸值视为用户明确给出的条件，兼容模型输出与测试构造。"""
    if value is None:
        return {}
    if isinstance(value, (ConstraintValue, dict)):
        return value
    return {"value": value, "source": "user_explicit", "confirmation": "confirmed"}


class ConstraintValue(BaseModel):
    """单个行程条件：值从哪里来、是否已确认。"""

    value: str | int | float | None = None
    source: ConstraintSource = "none"
    confirmation: ConstraintConfirmation = "missing"
    original_text: str | None = None

    @model_validator(mode="after")
    def _normalize(self) -> "ConstraintValue":
        if isinstance(self.value, str):
            self.value = self.value.strip() or None
        if self.value is None:
            self.source = "none"
            self.confirmation = "missing"
            return self
        if self.source == "none":
            self.source = "model_inferred"
        # 推断值不能冒充用户确认的条件。
        if self.source == "model_inferred" and self.confirmation == "confirmed":
            self.confirmation = "unconfirmed"
        if self.confirmation == "missing":
            self.confirmation = (
                "confirmed" if self.source == "user_explicit" else "unconfirmed"
            )
        return self


class TravelCoordination(BaseModel):
    """模型输出：本轮条件补丁，逐项标注来源和确认状态。"""

    intent: QueryIntent
    destination: ConstraintValue = Field(default_factory=ConstraintValue)
    origin: ConstraintValue = Field(default_factory=ConstraintValue)
    transport_preference: list[ConstraintValue] = Field(default_factory=list)
    start_date: ConstraintValue = Field(default_factory=ConstraintValue)
    end_date: ConstraintValue = Field(default_factory=ConstraintValue)
    duration_days: ConstraintValue = Field(default_factory=ConstraintValue)
    budget: ConstraintValue = Field(default_factory=ConstraintValue)
    reply: str = ""
    # 用户开始全新行程时置 true，避免把上一轮的城市/交通偏好带进来。
    reset: bool = False

    @field_validator(*CONDITION_FIELDS, mode="before")
    @classmethod
    def _coerce_condition(cls, value: Any) -> Any:
        return _as_constraint(value)

    @field_validator("transport_preference", mode="before")
    @classmethod
    def _coerce_preferences(cls, value: Any) -> Any:
        if not value:
            return []
        return [_as_constraint(item) for item in value]


class TravelRequest(BaseModel):
    """校验闸门：构造成功就继续，抛 ValidationError 就追问。"""

    intent: QueryIntent
    destination: ConstraintValue
    origin: ConstraintValue = Field(default_factory=ConstraintValue)
    transport_preference: list[ConstraintValue] = Field(default_factory=list)
    start_date: ConstraintValue = Field(default_factory=ConstraintValue)
    end_date: ConstraintValue = Field(default_factory=ConstraintValue)
    duration_days: ConstraintValue = Field(default_factory=ConstraintValue)
    budget: ConstraintValue = Field(default_factory=ConstraintValue)

    @field_validator(*CONDITION_FIELDS, mode="before")
    @classmethod
    def _coerce_condition(cls, value: Any) -> Any:
        return _as_constraint(value)

    @field_validator("transport_preference", mode="before")
    @classmethod
    def _coerce_preferences(cls, value: Any) -> Any:
        if not value:
            return []
        return [_as_constraint(item) for item in value]

    @model_validator(mode="after")
    def _check_request(self) -> "TravelRequest":
        if self.destination.value is None:
            raise ValueError("地点不能为空。")
        if self.intent in {"trip_plan", "transport"} and self.origin.value is None:
            raise ValueError("缺少出发地。")
        if self.origin.value is not None:
            destination = str(self.destination.value).removesuffix("市")
            origin = str(self.origin.value).removesuffix("市")
            if destination == origin:
                raise ValueError("出发地与目的地相同，请确认。")
        return self


class PlanStep(BaseModel):
    """Planner 的一步：查某类数据，或者向用户追问。"""

    action: PlanAction
    query: str = ""
    question: str = ""
    # 这一步依赖哪些已确认条件；Executor 执行前会校验。
    uses: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_step(self) -> "PlanStep":
        if self.action == "ask_user":
            if not self.question.strip():
                raise ValueError("追问步骤必须填写 question。")
        allowed = set(CONDITION_FIELDS) | {"transport_preference"}
        unknown = [name for name in self.uses if name not in allowed]
        if unknown:
            raise ValueError(f"uses 含未知条件字段：{'、'.join(unknown)}。")
        return self


class TravelPlan(BaseModel):
    # 行程规划可能同时需要路线 + 景点 + 餐饮 + 住宿四类查询。
    steps: list[PlanStep] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def _ask_must_be_alone(self) -> "TravelPlan":
        if any(step.action == "ask_user" for step in self.steps) and len(self.steps) != 1:
            raise ValueError("需要追问时只能输出一个 ask_user 步骤。")
        return self


class Attraction(BaseModel):
    # 推荐景点。score 只是排序依据，不代表全网热度。
    name: str
    address: str | None = None
    rating: float | None = None
    level: str | None = None
    ticket: str | None = None
    intro: str | None = None
    source: str | None = None
    score: float = 0.0


class AttractionItem(BaseModel):
    """景点搜索结果条目；拿不到的字段留空，不做补造。"""

    name: str
    address: str | None = None
    category: str | None = None
    rating: float | None = None


class DiningItem(BaseModel):
    """餐饮搜索结果条目。"""

    name: str
    address: str | None = None
    cuisine: str | None = None
    rating: float | None = None
    price_level: str | None = None


class AccommodationItem(BaseModel):
    """住宿搜索结果条目。"""

    name: str
    address: str | None = None
    accommodation_type: str | None = None
    rating: float | None = None
    price_level: str | None = None


class PlaceSearchResult(BaseModel):
    """搜索结果的统一外壳；子类固定 items 类型，避免串类别。"""

    city: str


class AttractionSearchResult(PlaceSearchResult):
    items: list[AttractionItem] = Field(default_factory=list)


class DiningSearchResult(PlaceSearchResult):
    items: list[DiningItem] = Field(default_factory=list)


class AccommodationSearchResult(PlaceSearchResult):
    items: list[AccommodationItem] = Field(default_factory=list)


class ToolError(BaseModel):
    """工具失败的结构化原因；Reporter 只按 code 给建议，不推断细节。"""

    code: Literal[
        "missing_parameter", "parameter_error", "unsupported_mode",
        "provider_error", "internal_error",
    ]
    message: str


class ToolResult(BaseModel):
    """一次查询的明确结果，供 Executor 写入、Reporter 播报。

    ok：查到结果，填写 result；
    empty：查询正常完成但没有匹配，result 为空列表或空结果对象；
    error：查询未正常完成，填写 error；retryable 仅表示“稍后重试是否可能有效”，
    本次执行不会自动重试。
    """

    tool: str
    status: Literal["ok", "empty", "error"]
    query: str
    result: dict[str, Any] | list[Any] | None = None
    error: ToolError | None = None
    retryable: bool = False

    @model_validator(mode="after")
    def _check_result(self) -> "ToolResult":
        if self.status == "ok" and self.result is None:
            raise ValueError("成功结果必须带 result。")
        if self.status == "error":
            if self.error is None:
                raise ValueError("失败结果必须带 error。")
        elif self.error is not None:
            raise ValueError("非失败结果不应带 error。")
        if self.status == "empty" and self.result is None:
            self.result = []
        if self.status != "error" and self.retryable:
            self.retryable = False
        return self


class TravelState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    question: str | None
    travel_request: dict[str, Any] | None
    plan: dict[str, Any] | None
    tool_results: list[dict[str, Any]]
    final_report: str


def initial_state(question: str = "") -> dict[str, Any]:
    from langchain_core.messages import HumanMessage

    return {
        "messages": [HumanMessage(content=question)] if question else [],
        "question": question.strip() or None,
        "travel_request": None,
        "plan": None,
        "tool_results": [],
        "final_report": "",
    }
