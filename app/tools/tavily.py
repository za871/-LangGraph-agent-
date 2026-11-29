"""Tavily 客户端构建：优先官方 SDK，不可用时退回 HTTP 接口。"""

from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

from ._common import ROOT


def tavily_api_key() -> str | None:
    """读取 .env 里的 TAVILY_API_KEY；未配置时返回 None。"""
    load_dotenv(ROOT / ".env")
    return os.getenv("TAVILY_API_KEY")


def _tavily_client(api_key: str) -> Any:
    try:
        from tavily import TavilyClient
    except ImportError:
        return _TavilyHTTP(api_key)
    return TavilyClient(api_key=api_key)


class _TavilyHTTP:
    """Tavily Search API 的最小 HTTP 客户端，接口与 SDK 的 search() 对齐。"""

    def __init__(self, api_key: str):
        self._api_key = api_key

    def search(self, query: str, **kwargs: Any) -> dict[str, Any]:
        payload = {"api_key": self._api_key, "query": query, **kwargs}
        response = requests.post(
            "https://api.tavily.com/search", json=payload, timeout=15
        )
        if not response.ok:
            raise RuntimeError(f"Tavily 接口 HTTP {response.status_code}")
        return response.json()
