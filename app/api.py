"""本地 Web 演示接口：把 LangGraph 主图暴露成 HTTP，并托管单页前端。

    py -3.12 -m uvicorn app.api:app --port 8000
    → 浏览器打开 http://127.0.0.1:8000

只做本地演示：没有数据库、登录或部署配置；多轮状态沿用图里的 MemorySaver。
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.graph import build_graph
from app.llm import create_model

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "web"
MAX_MESSAGE_CHARS = 500
REQUIRED_ENV = ("OPENAI_API_KEY", "OPENAI_MODEL")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    thread_id: str | None = None


def _mask(text: str) -> str:
    """错误信息回传前抹掉密钥，避免出现在页面或日志里。"""
    for key in (
        os.getenv("OPENAI_API_KEY"),
        os.getenv("AMAP_API_KEY"),
        os.getenv("TAVILY_API_KEY"),
    ):
        if key:
            text = text.replace(key, "***")
    return text[:200]


def _reply_kind(state: dict[str, Any]) -> str:
    """本轮回复是查询播报、追问，还是普通消息。"""
    if state.get("tool_results"):
        return "report"
    steps = (state.get("plan") or {}).get("steps") or []
    if len(steps) == 1 and steps[0].get("action") == "ask_user":
        return "ask_user"
    return "message"


def create_app(graph: Any = None) -> FastAPI:
    """创建应用；`graph` 可注入替身，测试不访问网络。"""
    app = FastAPI(
        title="旅行规划助手 · Web 演示",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    # 允许直接双击打开的前端页面访问本地接口。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.state.graph = graph

    def get_graph():
        if app.state.graph is None:
            # 首次请求才创建模型，导入模块时不依赖密钥。
            app.state.graph = build_graph(create_model(), trace=None)
        return app.state.graph

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        if app.state.graph is not None:
            return {"ready": True, "missing": []}
        missing = [name for name in REQUIRED_ENV if not os.getenv(name)]
        return {"ready": not missing, "missing": missing}

    @app.post("/api/chat")
    def chat(body: ChatIn):
        message = body.message.strip()
        if not message:
            raise HTTPException(status_code=400, detail="请输入旅行需求。")

        thread_id = (body.thread_id or "").strip() or uuid.uuid4().hex[:8]
        try:
            graph_instance = get_graph()
        except Exception:
            raise HTTPException(
                status_code=503,
                detail="模型未配置：请在 .env 中设置 OPENAI_API_KEY 与 OPENAI_MODEL 后重试。",
            )

        config = {"configurable": {"thread_id": thread_id}}
        try:
            state = graph_instance.invoke(
                {"question": message, "messages": [HumanMessage(content=message)]},
                config,
            )
        except Exception as exc:
            # 不返回堆栈；错误文本先抹掉密钥再截断。
            return JSONResponse(
                status_code=502,
                content={
                    "ok": False,
                    "thread_id": thread_id,
                    "message": f"模型调用失败：{_mask(str(exc)) or type(exc).__name__}",
                },
            )

        return {
            "ok": True,
            "thread_id": thread_id,
            "kind": _reply_kind(state),
            "travel_request": state.get("travel_request"),
            "plan": state.get("plan"),
            "tool_results": state.get("tool_results") or [],
            "final_report": state.get("final_report") or "",
        }

    if WEB_DIR.is_dir():
        # 根路径托管单页前端；API 路由注册在前，优先匹配。
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
    return app


app = create_app()
