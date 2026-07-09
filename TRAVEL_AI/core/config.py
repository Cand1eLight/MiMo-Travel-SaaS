"""core/config.py — 集中管理环境变量读取"""

from __future__ import annotations

import sys

from dotenv import load_dotenv
import os

# 启动时立即加载 .env
load_dotenv()

# ──────────────────────────── 环境变量 ────────────────────────────

AMAP_WEB_KEY: str | None = os.getenv("AMAP_WEB_KEY")
MIMO_API_KEY: str | None = os.getenv("MIMO_API_KEY")
MIMO_BASE_URL: str | None = os.getenv("MIMO_BASE_URL", "https://api.xiaomimimo.com/v1")


def validate_env() -> None:
    """校验必要环境变量是否已配置，缺失则报错退出。"""
    if not AMAP_WEB_KEY:
        print("\033[91m\033[1m[ERR ]\033[0m AMAP_WEB_KEY is not set in environment / .env file", file=sys.stderr)
        sys.exit(1)
    if not MIMO_API_KEY:
        print("\033[91m\033[1m[ERR ]\033[0m MIMO_API_KEY is not set in environment / .env file", file=sys.stderr)
        sys.exit(1)
