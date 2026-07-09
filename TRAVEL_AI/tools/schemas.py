"""tools/schemas.py — 大模型 Tools JSON Schema 定义"""

from __future__ import annotations

from typing import Any

# ────────────────────── 工具调度表（tool_name -> handler） ─────────

from tools.amap_tools import (
    geocode,
    poi_search,
    walking_route,
    driving_route,
    transit_route,
)

_TOOLS: dict[str, Any] = {
    "geocode": geocode,
    "poi_search": poi_search,
    "walking_route": walking_route,
    "driving_route": driving_route,
    "transit_route": transit_route,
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
