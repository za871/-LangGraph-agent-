"""高德 Web 服务的最小 HTTP 客户端。"""

from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

from ._common import ROOT


def _amap_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.getenv("AMAP_API_KEY")
    if not key:
        raise RuntimeError("未配置 AMAP_API_KEY：请在项目 .env 中填写。")
    return key


def _amap_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    """调用高德接口并统一校验 status/errcode。"""
    response = requests.get(
        f"https://restapi.amap.com{path}", params=params, timeout=10
    )
    if not response.ok:
        # 不把带 key 的完整 URL 放进异常，避免密钥泄露。
        raise RuntimeError(f"高德接口 HTTP {response.status_code}")
    data = response.json()
    if data.get("status") is not None and str(data["status"]) != "1":
        raise RuntimeError(f"高德接口错误：{data.get('info') or '未知错误'}")
    if data.get("errcode") not in (None, 0, "0"):
        raise RuntimeError(f"高德接口错误：{data.get('errmsg') or '未知错误'}")
    return data
