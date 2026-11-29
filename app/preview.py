"""命令行演示：多轮 Coordinator → Planner → Executor → Reporter。

    py -3.12 app\\preview.py "从上海去杭州玩三天，想坐高铁"
    py -3.12 app\\preview.py            # 交互式，同一 thread 内保留上下文
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from langchain_core.messages import HumanMessage

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.graph import build_graph  # noqa: E402
from app.llm import create_model  # noqa: E402
from app.schema import initial_state  # noqa: E402


def _print_result(result: dict) -> None:
    if result.get("final_report"):
        print(result["final_report"])
    elif result.get("plan"):
        print(json.dumps(result["plan"], ensure_ascii=False, indent=2))
    else:
        print(json.dumps(result.get("travel_request"), ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="?", help="用户请求；省略则进入交互模式。")
    parser.add_argument("--thread", default="cli", help="多轮会话 ID，默认 cli。")
    args = parser.parse_args()

    try:
        model = create_model()
    except Exception as exc:
        parser.exit(2, f"{exc}\n")

    graph = build_graph(model, trace=None)
    config = {"configurable": {"thread_id": args.thread}}

    if args.text:
        _print_result(graph.invoke(initial_state(args.text), config))
        return

    print("输入旅行需求，直接回车或输入 exit 退出。同一会话会保留上一轮条件。")
    while True:
        try:
            line = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line or line.lower() in {"exit", "quit", "退出"}:
            break
        result = graph.invoke(
            {"question": line, "messages": [HumanMessage(content=line)]}, config
        )
        _print_result(result)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
