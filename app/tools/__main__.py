"""`python -m app.tools` 的入口。"""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
