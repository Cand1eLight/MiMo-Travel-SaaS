from __future__ import annotations

import asyncio
import datetime
import json
import math
import os
import re
from urllib.parse import quote_plus
from typing import Any, Dict, List, Optional

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from core.config import MIMO_API_KEY, MIMO_BASE_URL
from core_algorithm.optw_scheduler import AdvancedOPTWScheduler

AMAP_REST_KEY = os.environ.get("AMAP_REST_KEY", "")
AMAP_ROUTE_TIMEOUT = 8.0
AMAP_SEARCH_TIMEOUT = 10.0
_amap_search_lock = asyncio.Lock()


def _red(message: str) -> None:
    print(f"[WARN] {message}")


def _haversine_km(origin: List[float], destination: List[float]) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, [origin[0], origin[1], destination[0], destination[1]])
    hav = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(hav))


def _parse_polyline(value: str) -> List[List[float]]:
    result: List[List[float]] = []
    for pair in value.split(";"):
        values = pair.split(",")
        if len(values) != 2:
            continue
        try:
            result.append([float(values[0]), float(values[1])])
        except ValueError:
            continue
    return result


async def _fetch_dense_route(origin: List[float], destination: List[float], mode: str, city: str) -> Dict[str, Any]:
    fallback = {"dense_path": [origin, destination], "distance_m": -1.0, "duration_s": -1.0, "cost_yuan": None, "transit_lines": []}
    if not AMAP_REST_KEY.strip():
        _red("AMAP_REST_KEY is missing; real routing was not attempted")
        return fallback
    if mode == "transit":
        endpoint = "https://restapi.amap.com/v3/direction/transit/integrated"
        params = {"key": AMAP_REST_KEY, "origin": f"{origin[0]},{origin[1]}", "destination": f"{destination[0]},{destination[1]}", "city": city, "cityd": city, "strategy": 0, "output": "JSON"}
    else:
        endpoint = "https://restapi.amap.com/v3/direction/driving" if mode == "driving" else "https://restapi.amap.com/v3/direction/walking"
        params = {"key": AMAP_REST_KEY, "origin": f"{origin[0]},{origin[1]}", "destination": f"{destination[0]},{destination[1]}"}
    try:
        async with httpx.AsyncClient(timeout=AMAP_ROUTE_TIMEOUT) as client:
            response = await client.get(endpoint, params=params)
            response.raise_for_status()
            data = response.json()
        if data.get("status") != "1":
            _red(f"AMap {mode} route failed: {data.get('info', 'unknown')}")
            return fallback
        route = data.get("route") or {}
        if mode == "transit":
            choices = route.get("transits") or []
            if not choices:
                return fallback
            choice = choices[0]
            dense_path: List[List[float]] = []
            transit_lines: List[str] = []
            for segment in choice.get("segments") or []:
                for step in (segment.get("walking") or {}).get("steps", []):
                    dense_path.extend(_parse_polyline(step.get("polyline", "")))
                for line in (segment.get("bus") or {}).get("buslines", []):
                    if line.get("name"):
                        transit_lines.append(str(line["name"]))
                    dense_path.extend(_parse_polyline(line.get("polyline", "")))
                railway = segment.get("railway") or {}
                railway_name = railway.get("name") or railway.get("trip")
                if railway_name:
                    transit_lines.append(str(railway_name))
                for stop in railway.get("spaces", []) or railway.get("stations", []):
                    dense_path.extend(_parse_polyline(stop.get("polyline", "")))
            return {"dense_path": dense_path or [origin, destination], "distance_m": float(choice.get("distance", 0)), "duration_s": float(choice.get("duration", 0)), "cost_yuan": choice.get("cost"), "transit_lines": transit_lines}
        paths = route.get("paths") or []
        if not paths:
            return fallback
        path = paths[0]
        dense_path: List[List[float]] = []
        for step in path.get("steps", []):
            dense_path.extend(_parse_polyline(step.get("polyline", "")))
        return {"dense_path": dense_path or [origin, destination], "distance_m": float(path.get("distance", 0)), "duration_s": float(path.get("duration", 0)), "cost_yuan": route.get("taxi_cost") if mode == "driving" else 0, "transit_lines": []}
    except Exception as exc:
        _red(f"AMap {mode} route request failed: {exc}")
        return fallback


async def _build_legs(itinerary: List[Dict[str, Any]], city: str = "Shanghai") -> List[Dict[str, Any]]:
    points = [point for point in itinerary if isinstance(point, dict) and "lng" in point and "lat" in point]
    legs: List[Dict[str, Any]] = []
    for index, (source, target) in enumerate(zip(points, points[1:])):
        origin = [float(source["lng"]), float(source["lat"])]
        destination = [float(target["lng"]), float(target["lat"])]
        distance_km = _haversine_km(origin, destination)
        mode = "walking" if distance_km <= 1.5 else ("transit" if distance_km <= 8.0 else "driving")
        route = await _fetch_dense_route(origin, destination, mode, city)
        legs.append({"mode": mode, "dense_path": route["dense_path"], "distance_m": route["distance_m"], "duration_min": round(route["duration_s"] / 60.0, 1) if route["duration_s"] > 0 else -1, "cost_yuan": route.get("cost_yuan"), "transit_lines": route.get("transit_lines", []), "from_poi": source, "to_poi": target, "from_name": source.get("name", f"Waypoint {index + 1}"), "to_name": target.get("name", f"Waypoint {index + 2}")})
    return legs


@tool
async def tool_search_pois(city: str, preference: str) -> str:
    """Search real AMap POIs. Every item contains name, duration_mins, lng and lat."""
    if not AMAP_REST_KEY.strip():
        raise RuntimeError("AMAP_REST_KEY is missing; refusing mock POI data")
    params = {"key": AMAP_REST_KEY, "keywords": preference or f"{city} attractions", "city": city, "citylimit": "true", "extensions": "all", "output": "JSON"}
    async with _amap_search_lock:
        for attempt in range(3):
            await asyncio.sleep(0.6 * (attempt + 1))
            async with httpx.AsyncClient(timeout=AMAP_SEARCH_TIMEOUT) as client:
                response = await client.get("https://restapi.amap.com/v3/place/text", params=params)
                response.raise_for_status()
                data = response.json()
            info = str(data.get("info", ""))
            if data.get("status") == "1":
                break
            if "CUQPS_HAS_EXCEEDED_THE_LIMIT" not in info:
                raise RuntimeError(f"AMap POI search failed: {info or 'unknown'}")
        else:
            raise RuntimeError("AMap POI search is rate limited after retries; wait briefly and try again")
    result: List[Dict[str, Any]] = []
    for poi in data.get("pois", []):
        location = poi.get("location", "")
        if "," not in location:
            continue
        try:
            lng, lat = (float(value) for value in location.split(",", 1))
        except ValueError:
            continue
        business = poi.get("biz_ext") if isinstance(poi.get("biz_ext"), dict) else {}
        item: Dict[str, Any] = {"name": poi.get("name", ""), "score": float(business.get("rating") or 7.5), "duration_mins": 90, "open_time": "00:00", "close_time": "23:59", "luggage_tolerance": 0.5, "is_rest_stop": False, "lng": lng, "lat": lat}
        for key in ("address", "type"):
            if poi.get(key):
                item[key] = str(poi[key])
        if not item.get("address"):
            address_parts = [poi.get("pname"), poi.get("cityname"), poi.get("adname"), poi.get("address")]
            resolved_address = "".join(str(part).strip() for part in address_parts if part)
            if resolved_address:
                item["address"] = resolved_address
        if not item.get("type") and poi.get("typecode"):
            item["type"] = str(poi["typecode"])
        website = poi.get("website") or business.get("website")
        if isinstance(website, str) and re.match(r"^https?://", website, re.I):
            item["website"] = website
        photos = poi.get("photos")
        if isinstance(photos, list):
            valid = [{"url": photo.get("url"), "title": photo.get("title", "")} for photo in photos if isinstance(photo, dict) and re.match(r"^https?://", str(photo.get("url", "")), re.I)]
            if valid:
                item["photos"] = valid
        result.append(item)
    if not result:
        raise RuntimeError("AMap POI search returned no coordinate-bearing POIs")
    return json.dumps(result, ensure_ascii=False)


@tool
def tool_calculate_itinerary(poi_list_json: str, start_location: str, start_hour: int = 9, max_budget_hours: float = 8.0, already_deposited_luggage: bool = False) -> str:
    """Plan an itinerary. Each POI requires name, duration_mins, lng and lat from search."""
    try:
        pois = json.loads(poi_list_json)
    except Exception as exc:
        return f"Invalid POI JSON: {exc}"
    if not isinstance(pois, list) or not pois:
        return "Invalid POI list"
    missing = [index for index, poi in enumerate(pois) if not isinstance(poi, dict) or not poi.get("name") or "duration_mins" not in poi or "lng" not in poi or "lat" not in poi]
    if missing:
        return f"Missing required POI fields at indexes: {missing}"
    try:
        scheduler = AdvancedOPTWScheduler(start_time=datetime.datetime.now().replace(hour=start_hour, minute=0, second=0, microsecond=0), max_budget_hours=max_budget_hours, user_profile={"luggage_count": 0 if already_deposited_luggage else 1})
        scheduled = scheduler.solve_cognitive_itinerary(pois, start_location) or pois
        source_by_name = {str(poi.get("name", "")): poi for poi in pois if isinstance(poi, dict)}
        enriched_schedule = []
        for item in scheduled:
            source = source_by_name.get(str(item.get("name", "")), {}) if isinstance(item, dict) else {}
            enriched_schedule.append({**source, **item} if isinstance(item, dict) else item)
        return json.dumps(enriched_schedule, ensure_ascii=False)
    except Exception as exc:
        _red(f"Scheduler failed: {exc}")
        return json.dumps(pois, ensure_ascii=False)


@tool
def tool_get_current_weather(city: str) -> str:
    """Return weather status."""
    return f"Weather service unavailable for {city}."


_SYSTEM_PROMPT = """You are MiMo Travel Agent. For route planning, always call tool_search_pois and tool_calculate_itinerary. Never invent coordinates.
[HIGHEST PRIORITY]: For route planning, itinerary tracks, or transportation between places, never output or fabricate lng/lat in text. Call the routing tools and use their real results. The system forwards GeoJSON to the frontend; answer with a natural-language itinerary.
[COORDINATE RULE]: When calling calculate_itinerary, preserve every lng and lat returned by search_pois. Use real API distance and duration; never fabricate data. Answer in Chinese when possible."""


_llm = ChatOpenAI(api_key=MIMO_API_KEY, base_url=MIMO_BASE_URL, model="mimo-v2.5-pro", temperature=0.4, streaming=True)
_poi_info_llm = ChatOpenAI(api_key=MIMO_API_KEY, base_url=MIMO_BASE_URL, model="mimo-v2.5-pro", temperature=0.1)


async def _enrich_pois_with_mimo(itinerary: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Add optional factual links without changing route or source POI fields."""
    names = [str(poi.get("name", "")).strip() for poi in itinerary if isinstance(poi, dict) and poi.get("name")]
    if not names:
        return itinerary

    prompt = (
        "请为以下真实景点补充简短百科摘要。只返回 JSON 数组，每项包含 name、summary、encyclopedia、gallery_url。"
        "summary 不超过 80 个中文字符；链接只能填写你能确认的 https URL，无法确认时填写空字符串。景点："
        + json.dumps(names, ensure_ascii=False)
    )
    try:
        response = await _poi_info_llm.ainvoke([HumanMessage(content=prompt)])
        raw = response.content if isinstance(response.content, str) else json.dumps(response.content, ensure_ascii=False)
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
            raw = re.sub(r"\s*```$", "", raw).strip()
        enriched = json.loads(raw)
        by_name = {str(item.get("name", "")): item for item in enriched if isinstance(item, dict)}
    except Exception as exc:
        _red(f"MiMo POI enrichment skipped: {exc}")
        by_name = {}

    merged = []
    for poi in itinerary:
        extra = by_name.get(str(poi.get("name", "")), {}) if isinstance(poi, dict) else {}
        safe = {
            key: value
            for key, value in extra.items()
            if key in {"summary", "encyclopedia", "gallery_url"}
            and (key == "summary" or (isinstance(value, str) and re.match(r"^https://", value, re.I)))
        }
        name = str(poi.get("name", "")).strip() if isinstance(poi, dict) else ""
        if "encyclopedia" not in safe:
            safe["encyclopedia"] = "https://www.baidu.com/s?wd=" + quote_plus(name + " 百科")
        if "gallery_url" not in safe:
            safe["gallery_url"] = "https://image.baidu.com/search/index?tn=baiduimage&word=" + quote_plus(name + " 图片")
        merged.append({**poi, **safe})
    return merged
def _create_agent():
    return create_react_agent(model=_llm, tools=[tool_search_pois, tool_calculate_itinerary, tool_get_current_weather], prompt=SystemMessage(content=_SYSTEM_PROMPT))


async def stream_react_agent(user_query: Any, messages: Optional[List[Dict[str, str]]] = None):
    agent = _create_agent()
    raw_messages = user_query if isinstance(user_query, list) else (messages or []) + [{"role": "user", "content": str(user_query)}]
    lc_messages = []
    for item in raw_messages:
        if not isinstance(item, dict) or not item.get("content"):
            continue
        content = str(item["content"])
        lc_messages.append(AIMessage(content=content) if item.get("role") == "assistant" else HumanMessage(content=content))
    if not lc_messages:
        yield {"type": "chunk", "content": "请输入旅行规划需求。"}
        return
    async for event in agent.astream_events({"messages": lc_messages}, version="v2"):
        event_name = event.get("event", "")
        if event_name == "on_chat_model_stream":
            chunk = event.get("data", {}).get("chunk")
            content = getattr(chunk, "content", "") if chunk else ""
            if isinstance(content, list):
                content = "".join(str(item.get("text", "")) if isinstance(item, dict) else str(item) for item in content)
            if content:
                yield {"type": "chunk", "content": str(content)}
        elif event_name == "on_tool_end" and event.get("name") == "tool_calculate_itinerary":
            try:
                output = event.get("data", {}).get("output", "")
                output = output.content if hasattr(output, "content") else output
                itinerary = json.loads(str(output))
                if isinstance(itinerary, list):
                    itinerary = await _enrich_pois_with_mimo(itinerary)
                    legs = await _build_legs(itinerary, "Shanghai")
                    if legs:
                        yield {"type": "map_data", "legs": legs}
            except Exception as exc:
                _red(f"Failed to build map data: {exc}")
