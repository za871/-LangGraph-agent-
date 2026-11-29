import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

# 模型和 Tavily 的密钥统一从项目根目录 .env 读取。
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def create_model():
    if not os.getenv("OPENAI_API_KEY") or not os.getenv("OPENAI_MODEL"):
        raise Exception("Please set OPENAI_API_KEY and OPENAI_MODEL")
    return ChatOpenAI(
        api_key=os.getenv("OPENAI_API_KEY"),
        model=os.getenv("OPENAI_MODEL"),
        base_url=os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_URL") or None,
        timeout=30,
        max_retries=3,
        # DeepSeek V4 默认开启思考模式，思考模式下不支持强制 tool_choice，
        # 与 with_structured_output 冲突，这里显式关闭。
        extra_body={"thinking": {"type": "disabled"}},
    )
