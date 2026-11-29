"""主图装配：Coordinator → Planner → Executor → Reporter。"""

from __future__ import annotations

from typing import Any, Callable

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.graph.nodes.coordinator import make_coordinator
from app.graph.nodes.executor import make_executor
from app.graph.nodes.planner import make_planner
from app.graph.nodes.reporter import make_reporter
from app.schema import TravelState


def build_graph(
    model: Any,
    *,
    trace: Callable[[str], None] | None = print,
    checkpointer: Any = None,
):
    builder = StateGraph(TravelState)
    builder.add_node("coordinator", make_coordinator(model, trace=trace))
    builder.add_node("planner", make_planner(model, trace=trace))
    builder.add_node("executor", make_executor(trace=trace))
    builder.add_node("reporter", make_reporter(model, trace=trace))
    builder.add_edge(START, "coordinator")
    # 协调器追问时结束本轮；条件齐全才进入 Planner。
    builder.add_conditional_edges(
        "coordinator",
        lambda state: END if state.get("final_report") else "planner",
        [END, "planner"],
    )
    # Planner 追问时结束本轮；否则执行计划里的查询。
    builder.add_conditional_edges(
        "planner",
        lambda state: END if state.get("final_report") else "executor",
        [END, "executor"],
    )
    builder.add_edge("executor", "reporter")
    builder.add_edge("reporter", END)
    # MemorySaver 让同一 thread_id 的多轮对话保留 travel_request。
    return builder.compile(checkpointer=checkpointer or MemorySaver())
