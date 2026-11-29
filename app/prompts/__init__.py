"""提示词加载：提示词与模块放在一起，命令行当前目录变化也不受影响。"""

from pathlib import Path


def load_prompt(name: str) -> str:
    return Path(__file__).with_name(f"{name}.md").read_text(encoding="utf-8")
