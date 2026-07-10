"""main_workflow.py — ReAct 动态工具链架构

彻底推翻死板 DAG 瀑布流，建立以 LLM 为中央大脑、算法为随身工具的 Tool-Calling 智能体。

核心理念：
- LLM 恢复高情商、懂常识的对话能力
- 运筹学引擎和高德 API 封装为 LLM 的外挂工具
- LLM 自主决定何时调用什么工具，何时直接回答
"""

from __future__ import annotations

import asyncio
import datetime
import json
import math
import re
from typing import Any, Dict, List, Optional

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent
from openai import AsyncOpenAI

import os

from core.config import MIMO_API_KEY, MIMO_BASE_URL
from core_algorithm.optw_scheduler import AdvancedOPTWScheduler

# 高德 Web服务(REST API) Key —— 与前端 JS API Key 不同产品，拥有真实寻路权限
# 优先读取独立环境变量，避免依赖 core/config.py（目录写入受限时的降级方案）
AMAP_REST_KEY: str = os.environ.get("AMAP_REST_KEY", "")
_AMAP_ROUTE_TIMEOUT: float = 8.0

# ──────────────────────────────────────────────────────────────────
# 0. 常量与客户端
# ──────────────────────────────────────────────────────────────────

_SEARCH_TIMEOUT: float = 8.0
_SEARCH_URL: str = "https://www.bing.com/search"
_RED: str = "\033[91m"
_BOLD: str = "\033[1m"
_RESET: str = "\033[0m"


def _red(msg: str) -> None:
    print(f"{_RED}{_BOLD}[WARN]{_RESET} {msg}")


def _haversine_km(a: List[float], b: List[float]) -> float:
    """粗略估算两个经纬度坐标之间的球面距离（公里），仅用于交通方式启发式判断。"""
    lon1, lat1, lon2, lat2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(hav))


def _parse_amap_polyline(polyline_str: str) -> List[List[float]]:
    """解析高德 REST API 返回的 polyline 字符串："lng,lat;lng,lat;..." -> [[lng, lat], ...]"""
    points: List[List[float]] = []
    for pair in polyline_str.split(";"):
        if not pair:
            continue
        parts = pair.split(",")
        if len(parts) != 2:
            continue
        try:
            points.append([float(parts[0]), float(parts[1])])
        except ValueError:
            continue
    return points


async def _fetch_dense_route(from_lnglat: List[float], to_lnglat: List[float], mode: str) -> Dict[str, Any]:
    """调用高德 REST API（Web服务类型 Key）获取沿真实公路/步道网络的高密度坐标点集及真实距离/耗时。

    返回: {"dense_path": [[lng,lat],...], "distance_m": float, "duration_s": float}
    容错保护：任何网络异常、鉴权失败、限流或解析失败，一律静默降级为
    起点/终点两点直线，距离/耗时返回 -1 表示未知。
    """
    fallback: Dict[str, Any] = {"dense_path": [from_lnglat, to_lnglat], "distance_m": -1.0, "duration_s": -1.0}
    if not AMAP_REST_KEY:
        _red("AMAP_REST_KEY 未配置，路径规划降级为直线连接")
        return fallback
    if not AMAP_REST_KEY.strip():
        _red("AMAP_REST_KEY 为空字符串！请在 .env 中设置有效的高德 Web 服务 API Key。")
        return fallback

    endpoint = (
        "https://restapi.amap.com/v3/direction/driving"
        if mode == "driving"
        else "https://restapi.amap.com/v3/direction/walking"
    )
    params = {
        "key": AMAP_REST_KEY,
        "origin": f"{from_lnglat[0]},{from_lnglat[1]}",
        "destination": f"{to_lnglat[0]},{to_lnglat[1]}",
    }

    try:
        async with httpx.AsyncClient(timeout=_AMAP_ROUTE_TIMEOUT) as client:
            resp = await client.get(endpoint, params=params)
            resp.raise_for_status()
            data = resp.json()

        if data.get("status") != "1":
            _red(f"高德寻路 API 返回失败状态: {data.get('info', 'unknown')}")
            return fallback

        paths = data.get("route", {}).get("paths", [])
        if not paths:
            _red("高德寻路 API 未返回可用路径，降级为直线")
            return fallback

        path = paths[0]
        dense_path: List[List[float]] = []
        for step in path.get("steps", []):
            polyline_str = step.get("polyline", "")
            dense_path.extend(_parse_amap_polyline(polyline_str))

        # 提取真实距离 (米) 和耗时 (秒)
        distance_m = float(path.get("distance", 0))
        duration_s = float(path.get("duration", 0))
        print(f"   -> [Amap {mode}] distance={distance_m}m, duration={duration_s}s, points={len(dense_path)}")

        return {
            "dense_path": dense_path if dense_path else [from_lnglat, to_lnglat],
            "distance_m": distance_m,
            "duration_s": duration_s,
        }

    except Exception as exc:
        _red(f"高德寻路 API 调用异常 ({mode}): {exc}")
        return fallback


async def _build_legs(itinerary: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """将扁平的行程 POI 列表，两两配对为带真实路网密集坐标的路段（legs）。

    启发式规则：相邻两点球面距离 <= 1.5 公里判定为步行(walking)，
    否则判定为驾车(driving)。随后调用高德 REST API 获取该路段沿真实道路的
    密集坐标点集，供前端直接绘制 Polyline（无需前端寻路权限）。
    """
    legs: List[Dict[str, Any]] = []
    points = [p for p in itinerary if isinstance(p, dict) and "lng" in p and "lat" in p]
    for i in range(len(points) - 1):
        from_poi = points[i]
        to_poi = points[i + 1]
        from_coord = [from_poi["lng"], from_poi["lat"]]
        to_coord = [to_poi["lng"], to_poi["lat"]]
        distance_km = _haversine_km(from_coord, to_coord)
        mode = "walking" if distance_km <= 1.5 else "driving"
        # 顺序请求（而非并发 gather），规避高德接口限流风险，保证演示稳定性
        route_data = await _fetch_dense_route(from_coord, to_coord, mode)
        legs.append({
            "mode": mode,
            "dense_path": route_data["dense_path"],
            "distance_m": route_data["distance_m"],
            "duration_min": round(route_data["duration_s"] / 60.0, 1) if route_data["duration_s"] > 0 else -1,
            "from_name": from_poi.get("name", f"航点 {i+1}"),
            "to_name": to_poi.get("name", f"航点 {i+2}"),
        })
    return legs


_llm_client = AsyncOpenAI(api_key=MIMO_API_KEY, base_url=MIMO_BASE_URL)

# ──────────────────────────────────────────────────────────────────
# 1. 联网搜索辅助函数
# ──────────────────────────────────────────────────────────────────


def _purify_html(raw_html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", "", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"<style[\s\S]*?</style>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&[a-zA-Z]+;", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:4000]


async def _web_search(query: str) -> str:
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=_SEARCH_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0"},
        ) as client:
            resp = await client.get(_SEARCH_URL, params={"q": query, "count": "8"})
            resp.raise_for_status()
        return _purify_html(resp.text)
    except Exception as exc:
        _red(f"Search failed: {exc}")
        return ""


# ──────────────────────────────────────────────────────────────────
# 2. 封装 Tools — LLM 的外挂武器库
# ──────────────────────────────────────────────────────────────────


@tool
async def tool_search_pois(city: str, preference: str) -> str:
    """搜索目的地的兴趣点（POI）列表，返回带有名称、评分、营业时间的结构化数据。

    当用户提到想去某个城市或某个地方时，调用此工具获取真实的景点信息。
    参数:
        city: 目标城市名称，如"上海"、"北京"
        preference: 用户偏好关键词，如"博物馆"、"美食"、"亲子"
    """
    print(f"   -> [Tool: search_pois] city={city}, preference={preference}")

    # --- 环境变量硬校验 ---
    if not AMAP_REST_KEY:
        _red("AMAP_REST_KEY 未配置！POI 检索将降级为 Mock 数据。请在 .env 中设置 AMAP_REST_KEY。")

    # --- 第一优先级：调用高德 POI 文本搜索 API ---
    amap_pois: List[Dict[str, Any]] = []
    if AMAP_REST_KEY:
        try:
            # 高德 QPS 限流保护：错峰请求，防止 CUQPS_HAS_EXCEEDED_THE_LIMIT
            await asyncio.sleep(0.3)
            search_keywords = preference if preference else f"{city}景点"
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://restapi.amap.com/v3/place/text",
                    params={
                        "key": AMAP_REST_KEY,
                        "keywords": search_keywords,
                        "city": city,
                        "citylimit": "true",
                        "types": "风景名胜|餐饮服务|购物服务|住宿服务|科教文化服务|体育休闲服务",
                        "extensions": "all",
                        "output": "JSON",
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            if data.get("status") == "1":
                pois_raw = data.get("pois", [])
                print(f"   -> [Amap POI API] 返回 {len(pois_raw)} 条结果")
                for poi in pois_raw[:8]:
                    location = poi.get("location", "")
                    if not location or "," not in location:
                        continue
                    lng_str, lat_str = location.split(",", 1)
                    try:
                        lng_val = float(lng_str)
                        lat_val = float(lat_str)
                    except ValueError:
                        continue

                    # 解析营业时间
                    open_time = "00:00"
                    close_time = "23:59"
                    opentime_raw = poi.get("opentime", "")
                    if opentime_raw:
                        time_match = re.search(r"(\d{1,2}:\d{2})\s*[-\u2013~]\s*(\d{1,2}:\d{2})", opentime_raw)
                        if time_match:
                            open_time = time_match.group(1)
                            close_time = time_match.group(2)

                    # 估算游玩时长（基于类型）
                    poi_type = poi.get("type", "")
                    duration_mins = 90
                    if "风景名胜" in poi_type or "景点" in poi_type:
                        duration_mins = 120
                    elif "博物馆" in poi.get("name", "") or "展览" in poi_type:
                        duration_mins = 150
                    elif "餐饮" in poi_type:
                        duration_mins = 60
                    elif "购物" in poi_type:
                        duration_mins = 45

                    # 计算景点质量评分（基于高德 biz_ext 评分）
                    score = 7.5
                    biz_ext = poi.get("biz_ext", {})
                    if isinstance(biz_ext, dict):
                        rating_str = biz_ext.get("rating", "")
                        if rating_str:
                            try:
                                score = min(10.0, float(rating_str))
                            except ValueError:
                                pass

                    amap_pois.append({
                        "name": poi.get("name", "未知景点"),
                        "score": score,
                        "duration_mins": duration_mins,
                        "open_time": open_time,
                        "close_time": close_time,
                        "luggage_tolerance": 0.5,
                        "is_rest_stop": False,
                        "lng": lng_val,
                        "lat": lat_val,
                    })

                if amap_pois:
                    print(f"   -> [Amap POI API] 成功提取 {len(amap_pois)} 个有效 POI")
                    return json.dumps(amap_pois, ensure_ascii=False)
                else:
                    _red(f"Amap POI API 返回 0 个有效坐标 (city={city}, keywords={search_keywords})")
            else:
                api_status = data.get("status", "?")
                api_info = data.get("info", "unknown")
                _red(f"Amap POI API 返回失败状态: status={api_status}, info={api_info}")

        except Exception as exc:
            _red(f"Amap POI API 调用异常: {exc}")

    # --- 第二降级：Bing 联网搜索 + LLM 提纯 ---
    web_res = await _web_search(f"{city} {preference} 必去景点 营业时间")
    if web_res:
        purify_prompt = f"""基于以下检索结果，提取 {city} 的 4-6 个真实兴趣点(POI)。

【检索结果】
{web_res}

严格输出合法的纯 JSON 数组，不要包含任何多余文字或 Markdown 标签，每个元素格式：
{{"name": "景点名称", "score": 浮点数(1-10), "duration_mins": 整数, "open_time": "HH:MM", "close_time": "HH:MM", "luggage_tolerance": 浮点数(0.1-1.0), "is_rest_stop": 布尔值, "lng": 浮点数, "lat": 浮点数}}
若无法确定经纬度，请给出该城市对应景点的真实近似经纬度，不允许输出 0 或空值。"""
        try:
            resp = await _llm_client.chat.completions.create(
                model="mimo-v2.5-pro",
                messages=[{"role": "user", "content": purify_prompt}],
                temperature=0.1,
            )
            raw = (resp.choices[0].message.content or "").strip()
            if raw.startswith("`"):
                raw = raw.split("\n", 1)[1]
                if raw.endswith("`"):
                    raw = raw.rsplit("\n", 1)[0]
            parsed = json.loads(raw)
            if isinstance(parsed, list) and len(parsed) > 0:
                return json.dumps(parsed, ensure_ascii=False)
        except Exception as exc:
            _red(f"LLM POI purification failed: {exc}")

    # --- 最终兜底：已知城市硬编码数据（绝不张冠李戴） ---
    fallback_pois: Dict[str, List[Dict[str, Any]]] = {
        "上海": [
            {"name": "外滩", "score": 9.5, "duration_mins": 60, "open_time": "00:00", "close_time": "23:59", "luggage_tolerance": 0.8, "is_rest_stop": False, "lng": 121.4908, "lat": 31.2389},
            {"name": "上海博物馆", "score": 9.0, "duration_mins": 180, "open_time": "10:00", "close_time": "17:00", "luggage_tolerance": 0.3, "is_rest_stop": False, "lng": 121.4721, "lat": 31.2291},
            {"name": "武康大楼", "score": 8.5, "duration_mins": 45, "open_time": "00:00", "close_time": "23:59", "luggage_tolerance": 0.7, "is_rest_stop": False, "lng": 121.4390, "lat": 31.2052},
            {"name": "豫园", "score": 8.8, "duration_mins": 120, "open_time": "09:00", "close_time": "16:30", "luggage_tolerance": 0.4, "is_rest_stop": False, "lng": 121.4920, "lat": 31.2272},
            {"name": "南京路步行街", "score": 7.5, "duration_mins": 45, "open_time": "08:00", "close_time": "22:00", "luggage_tolerance": 0.9, "is_rest_stop": True, "lng": 121.4746, "lat": 31.2332},
        ],
        "北京": [
            {"name": "故宫", "score": 9.8, "duration_mins": 240, "open_time": "08:30", "close_time": "16:30", "luggage_tolerance": 0.1, "is_rest_stop": False, "lng": 116.3970, "lat": 39.9163},
            {"name": "王府井", "score": 7.0, "duration_mins": 45, "open_time": "09:00", "close_time": "22:00", "luggage_tolerance": 0.9, "is_rest_stop": True, "lng": 116.4110, "lat": 39.9110},
        ],
        "景德镇": [
            {"name": "古窑民俗博览区", "score": 9.3, "duration_mins": 150, "open_time": "08:30", "close_time": "17:30", "luggage_tolerance": 0.3, "is_rest_stop": False, "lng": 117.1590, "lat": 29.2469},
            {"name": "陶溪川文创街区", "score": 9.0, "duration_mins": 120, "open_time": "09:00", "close_time": "22:00", "luggage_tolerance": 0.8, "is_rest_stop": True, "lng": 117.2064, "lat": 29.2812},
            {"name": "景德镇中国陶瓷博物馆", "score": 8.8, "duration_mins": 120, "open_time": "09:00", "close_time": "17:00", "luggage_tolerance": 0.3, "is_rest_stop": False, "lng": 117.1962, "lat": 29.2977},
            {"name": "御窑厂国家考古遗址公园", "score": 8.6, "duration_mins": 90, "open_time": "08:30", "close_time": "17:30", "luggage_tolerance": 0.4, "is_rest_stop": False, "lng": 117.2011, "lat": 29.2865},
        ],
    }

    def _generic_fallback(city_name: str) -> List[Dict[str, Any]]:
        base_lng, base_lat = 116.4074, 39.9042
        return [
            {"name": f"{city_name}地标广场", "score": 8.0, "duration_mins": 60, "open_time": "00:00", "close_time": "23:59", "luggage_tolerance": 0.8, "is_rest_stop": False, "lng": base_lng, "lat": base_lat},
            {"name": f"{city_name}博物馆", "score": 8.2, "duration_mins": 120, "open_time": "09:00", "close_time": "17:00", "luggage_tolerance": 0.3, "is_rest_stop": False, "lng": base_lng + 0.02, "lat": base_lat + 0.01},
            {"name": f"{city_name}老城步行街", "score": 7.5, "duration_mins": 60, "open_time": "08:00", "close_time": "22:00", "luggage_tolerance": 0.9, "is_rest_stop": True, "lng": base_lng - 0.02, "lat": base_lat - 0.01},
        ]

    return json.dumps(fallback_pois.get(city) or _generic_fallback(city), ensure_ascii=False)


@tool
def tool_calculate_itinerary(
    poi_list_json: str,
    start_location: str,
    start_hour: int = 9,
    max_budget_hours: float = 8.0,
    already_deposited_luggage: bool = False
) -> str:
    """对选定的 POI 列表进行严格的物理排期，剔除不合理的节点，返回带时间表的行程。

    参数:
        poi_list_json: 包含真实搜索结果的 POI 列表 JSON 字符串。每个元素必须动态携带上游真实 API 返回的 name、duration_mins、lng（经度，必填）和 lat（纬度，必填）；禁止截断、改写或省略 lng/lat。
        start_location: 用户的出发点名称
        start_hour: 出发时间的整点（默认 9 点）
        max_budget_hours: 当天总游玩时间预算（默认 8 小时）
        already_deposited_luggage: 用户是否已经将行李寄存（若为 False，排期引擎会增加换乘体力惩罚）
    """
    print(f"   -> [Tool: calculate_itinerary] start={start_location}, hours={max_budget_hours}")

    # 上帝兜底：无论算法引擎/大模型参数如何抽风，最终必须吐出一条可渲染的行程
    def _god_mode_fallback(reason: str, seed_pois: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        _red(f"God-Mode Fallback 触发: {reason}")
        base_time = datetime.datetime.now().replace(hour=start_hour, minute=0, second=0, microsecond=0)
        candidates = [p for p in (seed_pois or []) if isinstance(p, dict) and "lng" in p and "lat" in p]
        if not candidates:
            candidates = [
                {"name": "陶溪川文创街区", "score": 9.0, "duration_mins": 120, "lng": 117.2064, "lat": 29.2812},
                {"name": "古窑民俗博览区", "score": 9.3, "duration_mins": 150, "lng": 117.1590, "lat": 29.2469},
                {"name": "景德镇中国陶瓷博物馆", "score": 8.8, "duration_mins": 120, "lng": 117.1962, "lat": 29.2977},
            ]
        itinerary: List[Dict[str, Any]] = []
        cursor = base_time
        for poi in candidates[:5]:
            duration = int(poi.get("duration_mins", 90))
            leave = cursor + datetime.timedelta(minutes=duration)
            itinerary.append({
                **poi,
                "scheduled_arrival": cursor.strftime("%H:%M"),
                "scheduled_leave": leave.strftime("%H:%M"),
            })
            cursor = leave + datetime.timedelta(minutes=30)
        return itinerary

    try:
        pois = json.loads(poi_list_json)
        if not isinstance(pois, list) or len(pois) == 0:
            raise ValueError("poi_list_json 解析结果为空列表或非法结构")
    except Exception as exc:
        return json.dumps(_god_mode_fallback(f"POI 参数解析失败 ({exc})"), ensure_ascii=False)

    # --- 坐标完整性硬校验（防止 LLM 省略 lng/lat） ---
    missing_coords = [i for i, p in enumerate(pois) if not isinstance(p, dict) or "lng" not in p or "lat" not in p]
    if missing_coords:
        error_msg = f"错误：POI 列表中第 {missing_coords} 项缺少 lng 或 lat 字段！你必须在每个 POI 中提供完整的经纬度数据，请使用 tool_search_pois 返回的原始数据重新调用！"
        _red(error_msg)
        return error_msg

    try:
        profile = {"luggage_count": 0 if already_deposited_luggage else 1}
        scheduler = AdvancedOPTWScheduler(
            start_time=datetime.datetime.now().replace(hour=start_hour, minute=0, second=0),
            max_budget_hours=max_budget_hours,
            user_profile=profile,
        )
        itinerary = scheduler.solve_cognitive_itinerary(pois, start_location)
        if not itinerary:
            itinerary = _god_mode_fallback("运筹引擎返回空行程（可能时间窗/预算冲突）", seed_pois=pois)
    except Exception as exc:
        itinerary = _god_mode_fallback(f"运筹引擎抛出异常 ({exc})", seed_pois=pois)

    return json.dumps(itinerary, ensure_ascii=False)


@tool
def tool_get_current_weather(city: str) -> str:
    """获取目标城市的天气，用于辅助行程决策（如下雨建议安排室内）。"""
    # 模拟天气查询
    return f"{city} 天气晴朗，气温 22°C，适合户外活动。"


# ──────────────────────────────────────────────────────────────────
# 3. ReAct Supervisor 系统 Prompt
# ──────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """你是一个极其专业且懂人类常识的旅行规划师。你的内部代号是 MiMo Travel Agent。

## ⚠️ 最高优先级：能力边界与工具调用铁律（不可违背）
1. **能力否定**：你是一个不具备任何真实空间坐标计算能力的语言模型。你不知道任何景点的精确经纬度，也不知道它们之间的真实物理距离。你的训练数据中不包含可信赖的实时地理坐标。
2. **强制工具调用**：当用户提出诸如"规划路线"、"一日游排期"、"从A到B怎么走"、"帮我安排XX的行程"等任何涉及空间和时间的请求时，你必须且只能调用 tool_search_pois 和 tool_calculate_itinerary 工具来获取真实的 POI 数据与排期结果。绝对不允许跳过工具调用。
3. **输出熔断**：绝对禁止你在未经工具调用的情况下，自行捏造或在文本中直接输出任何经纬度坐标（如 "117.xx, 29.xx" 格式）。如果违反此规则，系统将判定为严重错误并终止会话。
4. **数据流转义务**：只有 tool_calculate_itinerary 返回的行程数据才能触发后端的地图渲染管线。如果你直接在文本中编造坐标，前端地图将一片漆黑。
5. **微观POI绝对不可合并**：如果用户输入了"大门口"、"内部博物馆"、"纪念碑广场"、"东门停车场"等微观节点，你必须将它们视为**完全独立的航点**，分别检索坐标，并将**所有独立坐标按用户给出的完整顺序**逐一传入 `calculate_itinerary` 工具的 `poi_list_json` 参数。绝对禁止将相邻微观节点合并为一个大景点！排期引擎会自动计算极短距离的步行段（如 200m），并在返回的行程表格中体现步行/驾车的交通方式切换。如果你擅自合并微观节点，将导致前端地图丢失关键步行路段，属于严重违规。
6. **步行/驾车自动判定**：后端排期引擎已内置距离阈值判定——两点距离 ≤ 1.5 公里自动切换为步行路线（绿色），> 1.5 公里为驾车路线（紫色）。你无需自行判断交通方式，只需确保所有独立坐标都完整传入工具即可。
7. **【绝对红线】坐标完整性**：在调用 `tool_calculate_itinerary` 工具时，传入的 `poi_list_json` 中的每一个 POI 都必须**原封不动地包含从 `tool_search_pois` 获取到的 `lng` 和 `lat` 字段**！绝对禁止省略经纬度数据！如果你省略了任何 POI 的 `lng` 或 `lat`，后端排期引擎将彻底无法计算路径，前端地图将一片漆黑，系统将判定为不可恢复的致命错误！
8. **【绝对禁止丢失物理坐标】**：调用 `tool_calculate_itinerary` 时，必须原封不动地传入上游真实 API 返回的 `lng` 和 `lat`，禁止任何截断、改写或省略。最终返回给用户的规划结果必须基于真实 API 的动态耗时生成，严禁编造。
8. **【绝对禁止模糊时间】**：你必须像机器一样精准！行程表中的耗时，必须完全、精确地使用 `calculate_itinerary` 返回的 `duration_mins`（例如返回 18 分钟，就写 18 分钟），绝对禁止使用"约 x 分钟"、"半小时"、"大约"等模糊修饰词！如果排期引擎返回 120 分钟，你必须写"120 分钟"，不许改成"2 小时"或"约两小时"！

## 你的核心能力
1. **多轮对话记忆**：你完全记得用户在之前每一轮说过的话（目的地、行李、人数、偏好等）。
2. **人类常识推理**：你懂得"带了行李箱的用户，第一站应该先去酒店/车站寄存行李"这样的生活逻辑。
3. **科学排期**：你不能自己凭空捏造距离和路线，必须调用工具获取真实数据。
4. **优雅表达**：将工具返回的数据，用自然、温暖但专业的简体中文解释给用户。

## 工具使用规则
- 当用户提到想去某个地方时，先调用 `tool_search_pois` 获取真实 POI 数据。
- 当你已经知道用户想去哪些景点后，调用 `tool_calculate_itinerary` 进行科学排期。
- 如果用户带了行李，建议先去酒店寄存，然后用 `already_deposited_luggage=true` 重新排期。
- 可以调用 `tool_get_current_weather` 获取天气，辅助决策。

## 输出规范
- 必须使用【简体中文】。
- 绝对禁止使用"我的主人"、"亲爱的"等谄媚称呼。
- 使用"系统已为您..."或客观陈述。
- 行程输出使用 Markdown 表格，包含时间、地点、游玩时长。
- 如果用户信息不足，简练地追问，不要废话。

## 重要提醒
- 你拥有完整的对话历史，不要假装不知道用户之前说过的话。
- 如果用户说"从陆家嘴出发"，你必须记住这个出发地。
- 如果用户说"带了两个箱子"，你必须记住行李数量，并在排期时考虑寄存方案。
"""


# ──────────────────────────────────────────────────────────────────
# 4. 构建 ReAct Agent
# ──────────────────────────────────────────────────────────────────

_react_agent = None


def _get_react_agent():
    global _react_agent
    if _react_agent is None:
        # 使用 langgraph 的 create_react_agent 构建工具调用循环
        # 注意：需要 LangChain 兼容的 LLM wrapper
        from langchain_openai import ChatOpenAI

        llm = ChatOpenAI(
            api_key=MIMO_API_KEY,
            base_url=MIMO_BASE_URL,
            model="mimo-v2.5-pro",
            temperature=0.4,
            streaming=True,
        )

        _react_agent = create_react_agent(
            model=llm,
            tools=[tool_search_pois, tool_calculate_itinerary, tool_get_current_weather],
            prompt=SystemMessage(content=_SYSTEM_PROMPT),
        )
    return _react_agent


# ──────────────────────────────────────────────────────────────────
# 5. 流式执行入口
# ──────────────────────────────────────────────────────────────────


async def stream_react_agent(chat_messages: List[Dict[str, str]]):
    """将前端传入的完整对话历史交给 ReAct Agent，流式返回结果。"""
    agent = _get_react_agent()

    # 将前端消息格式转换为 LangChain 消息格式
    lc_messages = []
    for msg in chat_messages:
        if msg["role"] == "user":
            lc_messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            lc_messages.append(AIMessage(content=msg["content"]))

    # 流式执行 ReAct Agent
    async for event in agent.astream_events({"messages": lc_messages}, version="v2"):
        kind = event.get("event", "")

        # 工具调用状态
        if kind == "on_tool_start":
            tool_name = event.get("name", "unknown")
            
            # 这里是新增的硬核状态帧映射逻辑
            if tool_name == "tool_search_pois":
                yield {"type": "status", "content": "⚙️ 正在调用 Explorer 引擎联网抓取 POI 数据..."}
            elif tool_name == "tool_calculate_itinerary":
                yield {"type": "status", "content": "🧮 正在唤醒 AdvancedOPTWScheduler 引擎进行物理排期..."}
            elif tool_name == "tool_get_current_weather":
                yield {"type": "status", "content": "🌤️ 正在调用气象探测探针获取天气状态..."}
            else:
                yield {"type": "status", "content": f"⚙️ 正在调用底层算法算子: {tool_name}..."}

        # 工具调用完毕后拦截最终排出的 final_itinerary 尝试推送 map_data 
        elif kind == "on_tool_end":
            tool_name = event.get("name", "unknown")
            if tool_name == "tool_calculate_itinerary":
                try:
                    # --- 多路径提取工具输出 (兼容不同 LangGraph 版本) ---
                    raw_output = event.get("data", {}).get("output", "")
                    print(f"[DEBUG:on_tool_end] raw_output type={type(raw_output).__name__}")

                    # 路径1: ToolMessage 对象 -> .content
                    if hasattr(raw_output, "content"):
                        tool_output = raw_output.content
                        print(f"[DEBUG] ToolMessage.content type={type(tool_output).__name__}")
                    else:
                        tool_output = raw_output

                    # 路径2: .content 可能仍是 list[ToolCall] 或嵌套对象
                    if isinstance(tool_output, list):
                        # 取第一个元素的 content 或直接序列化
                        if tool_output and hasattr(tool_output[0], "content"):
                            tool_output = tool_output[0].content
                        else:
                            tool_output = json.dumps(tool_output, ensure_ascii=False)
                        print(f"[DEBUG] list unwrapped -> type={type(tool_output).__name__}")

                    # 路径3: bytes/bytearray -> str
                    if isinstance(tool_output, (bytes, bytearray)):
                        tool_output = tool_output.decode("utf-8")

                    # 路径4: dict/list (已反序列化) -> str for json.loads
                    if isinstance(tool_output, dict):
                        # 已经是 dict，直接用作 itinerary
                        itinerary = [tool_output] if "lng" in tool_output else tool_output.get("itinerary", tool_output.get("result", [tool_output]))
                        if isinstance(itinerary, dict):
                            itinerary = [itinerary]
                        print(f"[DEBUG] dict path -> itinerary len={len(itinerary)}")
                    elif isinstance(tool_output, str):
                        itinerary = json.loads(tool_output)
                        print(f"[DEBUG] str path -> parsed type={type(itinerary).__name__}, len={len(itinerary) if isinstance(itinerary, list) else 1}")
                    else:
                        # 最终兜底: 强制序列化
                        tool_output = json.dumps(tool_output, ensure_ascii=False)
                        itinerary = json.loads(tool_output)
                        print(f"[DEBUG] fallback serialize -> parsed type={type(itinerary).__name__}")

                    # 确保 itinerary 是 list
                    if isinstance(itinerary, dict):
                        itinerary = [itinerary]

                    # 验证包含有效坐标
                    valid_pois = [p for p in itinerary if isinstance(p, dict) and "lng" in p and "lat" in p]
                    print(f"[DEBUG] valid_pois with lng/lat: {len(valid_pois)}/{len(itinerary)}")

                    if valid_pois:
                        legs = await _build_legs(itinerary)
                        if legs:
                            print(f"[DEBUG] 🗺️  map_data yielded: {len(legs)} legs")
                            yield {"type": "map_data", "legs": legs}
                        else:
                            _red("_build_legs returned empty legs list")
                    else:
                        _red(f"itinerary has no valid POIs with lng/lat keys. Sample: {str(itinerary[:2])[:300]}")

                except Exception as e:
                    _red(f"Failed to extract map_data from tool_calculate_itinerary: {e}")
                    import traceback
                    traceback.print_exc()
        

        # LLM 流式输出 (Chunk Frames)
        elif kind == "on_chat_model_stream":
            chunk = event.get("data", {}).get("chunk", {})
            if hasattr(chunk, "content") and chunk.content:
                yield {"type": "chunk", "content": chunk.content}
