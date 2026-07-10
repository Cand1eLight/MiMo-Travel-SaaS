"""main.py - Travel AI FastAPI ASGI entry (SSE).

ReAct 动态工具链架构：LLM 为中央大脑，算法为随身工具。
支持字符级流式打字机效果。

启动命令:
  uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncGenerator, Dict, List, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from api.schemas import MessageItem, TravelRequest
from core.config import validate_env
from main_workflow import stream_react_agent

# ──────────────────────────────────────────────────────────────────
# FastAPI 实例
# ──────────────────────────────────────────────────────────────────

app = FastAPI(title="MiMo Travel API — ReAct Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup() -> None:
    validate_env()
    print("\x1b[92m\x1b[1m[OK]\x1b[0m ReAct Agent ready.\n")


# ──────────────────────────────────────────────────────────────────
# SSE 帧构造器
# ──────────────────────────────────────────────────────────────────

_SSE_NEWLINE = "\n\n"


def _sse_status(content: str) -> str:
    return f"data: {json.dumps({'type': 'status', 'content': content}, ensure_ascii=False)}{_SSE_NEWLINE}"


def _sse_chunk(content: str) -> str:
    return f"data: {json.dumps({'type': 'chunk', 'content': content}, ensure_ascii=False)}{_SSE_NEWLINE}"


def _sse_map_data(legs: List[Dict[str, Any]]) -> str:
    return f"data: {json.dumps({'type': 'map_data', 'legs': legs}, ensure_ascii=False)}{_SSE_NEWLINE}"


def _sse_error(content: str) -> str:
    return f"data: {json.dumps({'type': 'error', 'content': content}, ensure_ascii=False)}{_SSE_NEWLINE}"


def _sse_done() -> str:
    return f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}{_SSE_NEWLINE}"


# ──────────────────────────────────────────────────────────────────
# 辅助函数
# ──────────────────────────────────────────────────────────────────


# 隐形拦截器：在每条用户输入的末尾悄悄打上思想钢印，确保 LLM 不会偷懒拒绝调用工具
_ENFORCEMENT_SUFFIX = (
    "\n\n[系统隐藏级别约束：请仔细分析我上述的意图。如果我表达了任何关于"
    "路线规划、旅游排期、怎么走的需求，你必须调用 calculate_itinerary 等排期工具，"
    "绝对禁止仅使用纯文本回复或凭空捏造经纬度！]"
)

def _to_chat_messages(messages: Optional[List[MessageItem]], fallback_query: Optional[str]) -> List[Dict[str, str]]:
    if messages:
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        # 对最后一条用户消息注入隐形约束
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i]["role"] == "user":
                msgs[i]["content"] = msgs[i]["content"] + _ENFORCEMENT_SUFFIX
                break
        return msgs
    return [{"role": "user", "content": (fallback_query or "") + _ENFORCEMENT_SUFFIX}]


# ──────────────────────────────────────────────────────────────────
# SSE 事件生成器
# ──────────────────────────────────────────────────────────────────


async def _sse_generator(chat_messages: List[Dict[str, str]]) -> AsyncGenerator[str, None]:
    """核心 SSE 生成器：桥接 ReAct Agent 与前端。"""
    try:
        async for event in stream_react_agent(chat_messages):
            event_type = event.get("type", "")
            content = event.get("content", "")

            if event_type == "status":
                yield _sse_status(content)
            
            elif event_type == "map_data":
                 legs = event.get("legs", [])
                 print(f"\033[92m[SSE]\033[0m Forwarding map_data: {len(legs)} legs")
                 yield _sse_map_data(legs)

            elif event_type == "chunk":
                # 逐字符伪流式打字机效果
                for char in content:
                    yield _sse_chunk(char)
                    await asyncio.sleep(0.015)

        yield _sse_done()

    except Exception as exc:
        yield _sse_error(f"Agent error: {exc}")
        yield _sse_done()


# ──────────────────────────────────────────────────────────────────
# API 路由
# ──────────────────────────────────────────────────────────────────


@app.post("/api/v1/travel/plan")
async def create_travel_plan(req: TravelRequest):
    chat_messages = _to_chat_messages(req.messages, req.user_query)
    return StreamingResponse(
        _sse_generator(chat_messages),
        media_type="text/event-stream",
    )
