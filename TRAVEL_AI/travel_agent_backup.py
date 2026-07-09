"""travel_agent.py  —  Amap + MiMo 智能旅行规划 Agent

绝对禁止修改 amap_mvp_test.py。
本文件独立运行：python travel_agent.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any, Final

import httpx
from dotenv import load_dotenv
from openai import AsyncOpenAI

import os

# ──────────────────────────── 环境变量 ────────────────────────────

AMAP_WEB_KEY: str | None = None
MIMO_API_KEY: str | None = None
MIMO_BASE_URL: str | None = None

# ──────────────────────────── 常量 ────────────────────────────────

_GEOCODE_URL: Final = "https://restapi.amap.com/v3/geocode/geo"
_POI_SEARCH_URL: Final = "https://restapi.amap.com/v3/place/text"
_WALK_URL: Final = "https://restapi.amap.com/v3/direction/walking"
_DRIVE_URL: Final = "https://restapi.amap.com/v3/direction/driving"
_TRANSIT_URL: Final = "https://restapi.amap.com/v3/direction/transit/integrated"
_TIMEOUT: Final = 15.0
_MAX_AGENT_ROUNDS: Final = 20

# ──────────────────────────── 终端色彩 ────────────────────────────

_CYAN = "\033[96m"
_GREEN = "\033[92m"
_YELLOW = "\033[93m"
_RED = "\033[91m"
_BOLD = "\033[1m"
_RESET = "\033[0m"


def _cprint(color: str, prefix: str, msg: str) -> None:
    print(f"{color}{_BOLD}[{prefix}]{_RESET} {msg}")


def _info(msg: str) -> None:
    _cprint(_CYAN, "INFO", msg)


def _ok(msg: str) -> None:
    _cprint(_GREEN, " OK ", msg)


def _tool(msg: str) -> None:
    _cprint(_YELLOW, "TOOL", msg)


def _red(msg: str) -> None:
    _cprint(_RED, "ERR ", msg)


# ──────────────────────────── 高德 API 基础层 ─────────────────────


def _check_status(data: dict, api_name: str) -> None:
    if data.get("status") != "1":
        info = data.get("info", "unknown")
        raise RuntimeError(f"{api_name} failed — status={data.get('status')}, info={info}")


async def _amap_geocode(address: str, city: str = "上海") -> dict[str, Any]:
    """地理编码：精确门牌地址 → 经纬度"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _GEOCODE_URL,
            params={"key": AMAP_WEB_KEY, "address": address, "city": city, "output": "JSON"},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    _check_status(data, "Geocoding")
    geocodes = data.get("geocodes") or []
    if not geocodes:
        raise LookupError(f"No geocode result for '{address}' (city={city})")
    geo = geocodes[0]
    location: str = geo["location"]
    lng, lat = location.split(",")
    return {
        "address": geo.get("formatted_address", address),
        "city": city,
        "longitude": lng.strip(),
        "latitude": lat.strip(),
    }


async def _amap_poi_search(keywords: str, city: str = "上海") -> dict[str, Any]:
    """POI 搜索：商业地标/景点/广场/酒店 → 标准名称 + 行政区 + 经纬度"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _POI_SEARCH_URL,
            params={
                "key": AMAP_WEB_KEY,
                "keywords": keywords,
                "city": city,
                "citylimit": "true",
                "output": "JSON",
            },
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    _check_status(data, "POI Search")
    pois = data.get("pois") or []
    if not pois:
        raise LookupError(f"No POI result for '{keywords}' (city={city})")
    best = pois[0]
    location: str = best.get("location", "")
    if not location:
        raise LookupError(f"POI '{keywords}' has no location data")
    lng, lat = location.split(",")
    return {
        "name": best.get("name", keywords),
        "adname": best.get("adname", "未知区域"),
        "address": best.get("address", ""),
        "city": city,
        "longitude": lng.strip(),
        "latitude": lat.strip(),
    }


async def _amap_walking_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
) -> dict[str, Any]:
    """步行路线规划：返回 {distance_m, duration_s}"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _WALK_URL,
            params={
                "key": AMAP_WEB_KEY,
                "origin": f"{origin_lng},{origin_lat}",
                "destination": f"{dest_lng},{dest_lat}",
                "output": "JSON",
            },
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    _check_status(data, "WalkingRoute")
    paths = (data.get("route") or {}).get("paths") or []
    if not paths:
        raise LookupError("No walking path found")
    return {
        "distance_m": int(paths[0]["distance"]),
        "duration_s": int(paths[0]["duration"]),
    }


async def _amap_driving_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
) -> dict[str, Any]:
    """驾车路线规划：返回 {distance_m, duration_s, taxi_cost_yuan}"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _DRIVE_URL,
            params={
                "key": AMAP_WEB_KEY,
                "origin": f"{origin_lng},{origin_lat}",
                "destination": f"{dest_lng},{dest_lat}",
                "output": "JSON",
            },
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    _check_status(data, "DrivingRoute")
    paths = (data.get("route") or {}).get("paths") or []
    if not paths:
        raise LookupError("No driving path found")
    path = paths[0]
    result: dict[str, Any] = {
        "distance_m": int(path["distance"]),
        "duration_s": int(path["duration"]),
    }
    taxi_cost = (data.get("route") or {}).get("taxi_cost")
    if taxi_cost:
        result["taxi_cost_yuan"] = taxi_cost
    return result


async def _amap_transit_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
    city: str = "上海",
    cityd: str = "上海",
) -> dict[str, Any]:
    """公共交通（公交/地铁）路线规划：返回关键换乘信息"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _TRANSIT_URL,
            params={
                "key": AMAP_WEB_KEY,
                "origin": f"{origin_lng},{origin_lat}",
                "destination": f"{dest_lng},{dest_lat}",
                "city": city,
                "cityd": cityd,
                "strategy": 0,
                "output": "JSON",
            },
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    _check_status(data, "TransitRoute")
    transits = (data.get("route") or {}).get("transits") or []
    if not transits:
        raise LookupError("No transit route found")
    best = transits[0]
    segments = best.get("segments") or []
    legs_info: list[dict[str, str]] = []
    for seg in segments:
        bus = seg.get("bus") or {}
        railway = seg.get("railway") or {}
        if railway:
            name = railway.get("name", "未知线路")
            legs_info.append({"type": "地铁/铁路", "line": name})
        elif bus:
            buslines = bus.get("buslines") or []
            if buslines:
                name = buslines[0].get("name", "未知公交")
                legs_info.append({"type": "公交", "line": name})
    return {
        "duration_s": int(best.get("duration", 0)),
        "distance_m": int(best.get("distance", 0)),
        "cost_yuan": best.get("cost", "未知"),
        "transit_count": len(segments),
        "legs": legs_info,
    }


# ────────────────────── 工具调度表 ────────────────────────────────

_TOOLS: dict[str, Any] = {
    "geocode": _amap_geocode,
    "poi_search": _amap_poi_search,
    "walking_route": _amap_walking_route,
    "driving_route": _amap_driving_route,
    "transit_route": _amap_transit_route,
}


# ────────────────────── Tool Definitions（JSON Schema） ───────────

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "geocode",
            "description": (
                "地理编码：将精确的门牌号地址（如'北京市朝阳区阜通东大街6号'）转换为经纬度。"
                "仅适用于包含街道+门牌号的精确地址。"
                "对于商业地标、景点、广场、酒店等 POI，必须使用 poi_search 工具。"
                "必须提供 city 参数以锁定搜索城市。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "address": {
                        "type": "string",
                        "description": "精确的门牌号地址，如'北京市朝阳区阜通东大街6号'",
                    },
                    "city": {
                        "type": "string",
                        "description": "查询城市中文名，如'上海'、'北京市'。必填。",
                    },
                },
                "required": ["address", "city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "poi_search",
            "description": (
                "POI 搜索：将商业地标、景点、广场、酒店、商圈等名称（如'SMP白玉兰广场'、'陆家嘴'、"
                "'东方明珠'）转换为精确经纬度和标准名称。"
                "返回结果包含 name（标准名称）、adname（所在行政区如'虹口区'）、经纬度。"
                "遇到地标类查询时必须使用此工具而非 geocode，以确保匹配到正确的知名地标。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "string",
                        "description": "POI 名称关键词，如'SMP白玉兰广场'、'陆家嘴'、'东方明珠'",
                    },
                    "city": {
                        "type": "string",
                        "description": "查询城市中文名，如'上海'。必填，限定搜索范围。",
                    },
                },
                "required": ["keywords", "city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "walking_route",
            "description": (
                "根据起终点经纬度计算步行路线的距离和耗时。"
                "经纬度格式为字符串，如 '121.497798'。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "origin_lng": {"type": "string", "description": "起点经度，如 '121.497798'"},
                    "origin_lat": {"type": "string", "description": "起点纬度，如 '31.249051'"},
                    "dest_lng": {"type": "string", "description": "终点经度，如 '121.494976'"},
                    "dest_lat": {"type": "string", "description": "终点纬度，如 '31.235639'"},
                },
                "required": ["origin_lng", "origin_lat", "dest_lng", "dest_lat"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "driving_route",
            "description": (
                "根据起终点经纬度计算驾车路线的距离、耗时和预估打车费。"
                "经纬度格式为字符串，如 '121.497798'。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "origin_lng": {"type": "string", "description": "起点经度，如 '121.497798'"},
                    "origin_lat": {"type": "string", "description": "起点纬度，如 '31.249051'"},
                    "dest_lng": {"type": "string", "description": "终点经度，如 '121.494976'"},
                    "dest_lat": {"type": "string", "description": "终点纬度，如 '31.235639'"},
                },
                "required": ["origin_lng", "origin_lat", "dest_lng", "dest_lat"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transit_route",
            "description": (
                "根据起终点经纬度计算公共交通（公交/地铁）路线。"
                "返回最优换乘方案的耗时、费用和各段线路名称。"
                "必须提供出发城市 city 和到达城市 cityd。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "origin_lng": {"type": "string", "description": "起点经度，如 '121.497798'"},
                    "origin_lat": {"type": "string", "description": "起点纬度，如 '31.249051'"},
                    "dest_lng": {"type": "string", "description": "终点经度，如 '121.494976'"},
                    "dest_lat": {"type": "string", "description": "终点纬度，如 '31.235639'"},
                    "city": {
                        "type": "string",
                        "description": "出发城市中文名，如 '上海'。必填。",
                    },
                    "cityd": {
                        "type": "string",
                        "description": "到达城市中文名，如 '上海'。同城出行时与 city 相同。",
                    },
                },
                "required": ["origin_lng", "origin_lat", "dest_lng", "dest_lat", "city", "cityd"],
            },
        },
    },
]


# ────────────────── 格式化辅助 ────────────────────────────────────


def _fmt_dur(seconds: int) -> str:
    m, s = divmod(seconds, 60)
    return f"{m} 分 {s} 秒" if m else f"{s} 秒"


def _fmt_dist(meters: int) -> str:
    if meters >= 1000:
        return f"{meters / 1000:.1f} km"
    return f"{meters} m"


# ────────────────── 核心：plan_travel_with_llm ────────────────────


async def _execute_tool_calls(tool_calls) -> list[dict[str, Any]]:
    """遍历执行所有 tool_calls，返回一组 tool 角色消息。"""
    tool_messages: list[dict[str, Any]] = []
    for tc in tool_calls:
        fn_name = tc.function.name
        fn_args: dict = json.loads(tc.function.arguments)
        _tool(f"调用 {fn_name}({json.dumps(fn_args, ensure_ascii=False)})")

        handler = _TOOLS.get(fn_name)
        if handler is None:
            result_payload = json.dumps(
                {"error": f"Unknown tool: {fn_name}"}, ensure_ascii=False
            )
        else:
            try:
                result = await handler(**fn_args)
                result_payload = json.dumps(result, ensure_ascii=False)
                _ok(f"{fn_name} => {result_payload}")
            except Exception as exc:
                result_payload = json.dumps({"error": str(exc)}, ensure_ascii=False)
                _red(f"{fn_name} => {exc}")

        tool_messages.append({
            "role": "tool",
            "tool_call_id": tc.id,
            "name": fn_name,
            "content": result_payload,
        })
    return tool_messages


async def plan_travel_with_llm(user_query: str) -> str:
    """
    Agent 循环：持续与 MiMo 大模型交互，直到模型给出最终自然语言规划。
    核心契约：
      1. assistant 消息（含 tool_calls）必须原封不动 append 进 messages。
      2. 随后 append 所有 tool 结果消息。
      3. 自动进入下一轮，让模型继续推理。
      4. 模型返回无 tool_calls 的消息时退出循环，输出最终文本。
    """
    client = AsyncOpenAI(api_key=MIMO_API_KEY, base_url=MIMO_BASE_URL)

    system_msg = (
        "你是一个极其严谨的旅行管家。你会利用工具查询真实的地理坐标与路线数据，"
        "为用户生成准确、实用的出行建议。\n\n"
        "【工具选择铁律——违反即视为严重错误】\n"
        "1. 如果用户给出的是精确到街道的门牌号地址（如'上海市虹口区东大名路1号'），"
        "请调用 geocode 工具。\n"
        "2. 如果用户给出的是商业地标、景点、广场、酒店、商圈名称"
        "（如：白玉兰广场、SMP白玉兰广场、陆家嘴、东方明珠、外滩、环球港），"
        "绝对禁止调用 geocode，必须且只能调用 poi_search 工具，并附带城市参数。"
        "poi_search 会返回标准名称和所在行政区（如'虹口区'），确保你匹配到的是正确的知名地标。\n"
        "3. 拿到精确经纬度后，再调用 walking_route、driving_route、transit_route "
        "三种路线工具，全面比较不同交通方式的耗时和费用。\n"
        "4. transit_route 的 city 和 cityd 参数必须与起终点所在城市一致。\n"
        "5. 回复用户时，请明确告知每个地点的标准名称和所在行政区，以确认定位准确。"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_query},
    ]

    _info(f"用户需求: {user_query}")
    _info("启动 Agent 循环，开始与 MiMo 大模型交互……")

    for round_num in range(1, _MAX_AGENT_ROUNDS + 1):
        _info(f"── 第 {round_num} 轮 ──")

        resp = await client.chat.completions.create(
            model="mimo-v2.5-pro",
            messages=messages,
            tools=TOOL_DEFINITIONS,
            tool_choice="auto",
            temperature=0.3,
        )

        assistant_msg = resp.choices[0].message

        # ── 无 tool_calls → 模型给出最终回答，退出循环 ──
        if not assistant_msg.tool_calls:
            messages.append(assistant_msg.model_dump(exclude_none=True))
            _ok("模型返回最终规划文本，Agent 循环结束。")
            return assistant_msg.content or ""

        # ── 有 tool_calls → 执行工具 ──
        _info(f"模型请求调用 {len(assistant_msg.tool_calls)} 个工具，开始执行本地测算……")

        # 关键：先把 assistant 消息（含 tool_calls）原样追加，保持上下文契约
        messages.append(assistant_msg.model_dump(exclude_none=True))

        # 执行所有工具调用，收集 tool 结果消息
        tool_messages = await _execute_tool_calls(assistant_msg.tool_calls)

        # 将 tool 结果逐条追加到 messages
        messages.extend(tool_messages)

        _info(f"第 {round_num} 轮工具执行完毕，进入下一轮推理……")

    _red(f"Agent 循环超过 {_MAX_AGENT_ROUNDS} 轮上限，强制退出。")
    return "抱歉，规划过程中未能在限定轮次内完成，请简化需求后重试。"


# ────────────────────── 终端美化打印 ──────────────────────────────


def _pretty_print(answer: str) -> None:
    """把模型返回的 Markdown 文本漂亮地打印到终端。"""
    border = "─" * 60
    print()
    print(f"{_CYAN}{_BOLD}╔══════════════════════════════════════════════════════════╗{_RESET}")
    print(f"{_CYAN}{_BOLD}║          🧳 MiMo × 高德 · 智能旅行规划                 ║{_RESET}")
    print(f"{_CYAN}{_BOLD}╚══════════════════════════════════════════════════════════╝{_RESET}")
    print()
    for line in answer.splitlines():
        print(f"  {line}")
    print()
    print(f"{_GREEN}{border}{_RESET}")
    print(f"{_GREEN}  ✅ 规划完成 — 基于高德真实物理数据 + MiMo 智能推理{_RESET}")
    print(f"{_GREEN}{border}{_RESET}")
    print()


# ────────────────────── 入口 ──────────────────────────────────────


async def main() -> None:
    global AMAP_WEB_KEY, MIMO_API_KEY, MIMO_BASE_URL

    load_dotenv()

    AMAP_WEB_KEY = os.getenv("AMAP_WEB_KEY")
    MIMO_API_KEY = os.getenv("MIMO_API_KEY")
    MIMO_BASE_URL = os.getenv("MIMO_BASE_URL", "https://api.xiaomimimo.com/v1")

    if not AMAP_WEB_KEY:
        _red("AMAP_WEB_KEY is not set in environment / .env file")
        sys.exit(1)
    if not MIMO_API_KEY:
        _red("MIMO_API_KEY is not set in environment / .env file")
        sys.exit(1)

    user_query = "我明天想去白玉兰广场和陆家嘴，看看怎么走，帮我评估一下耗时。"

    try:
        answer = await plan_travel_with_llm(user_query)
        _pretty_print(answer)
    except httpx.TimeoutException:
        _red("Network request timed out.")
        sys.exit(1)
    except RuntimeError as exc:
        _red(str(exc))
        sys.exit(1)
    except Exception as exc:
        _red(f"Unexpected error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
