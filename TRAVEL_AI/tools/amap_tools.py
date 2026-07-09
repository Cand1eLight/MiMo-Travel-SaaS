"""tools/amap_tools.py — 高德地图 Web 服务 API 工具函数

所有常量、状态校验、异步工具函数均在此文件中。
接入 AcademicTransitOptimizer + tqem_params 动态透传。
"""

from __future__ import annotations

from typing import Any, Dict, Final, Optional

import httpx

from core.config import AMAP_WEB_KEY
from transit_optimizer import AcademicTransitOptimizer

# ──────────────────────────── 常量 ────────────────────────────────

_GEOCODE_URL: Final = "https://restapi.amap.com/v3/geocode/geo"
_POI_SEARCH_URL: Final = "https://restapi.amap.com/v3/place/text"
_WALK_URL: Final = "https://restapi.amap.com/v3/direction/walking"
_DRIVE_URL: Final = "https://restapi.amap.com/v3/direction/driving"
_TRANSIT_URL: Final = "https://restapi.amap.com/v3/direction/transit/integrated"
_TIMEOUT: Final = 15.0

_DEFAULT_TQEM: Dict[str, float] = {
    "lambda_loss": 2.25,
    "max_physical_limit": 5000.0,
    "transfer_penalty_amplifier": 1.0,
}


# ──────────────────────────── 状态校验 ────────────────────────────


def check_status(data: dict, api_name: str) -> None:
    if data.get("status") != "1":
        info = data.get("info", "unknown")
        raise RuntimeError(f"{api_name} failed — status={data.get('status')}, info={info}")


# ──────────────────────────── 量化覆写 ────────────────────────────


def _build_optimizer(tqem_params: Optional[Dict[str, float]] = None) -> AcademicTransitOptimizer:
    params = tqem_params if tqem_params else _DEFAULT_TQEM
    user_profile = {
        "lambda_loss": params.get("lambda_loss", 2.25),
        "max_physical_limit": params.get("max_physical_limit", 5000.0),
    }
    return AcademicTransitOptimizer(
        expected_cost=15.0,
        expected_walk=1000.0,
        accumulated_steps=0,
        user_profile=user_profile,
    )


def _format_recommendation(
    mode: str,
    score: float,
    duration_min: float,
    cost_yuan: float,
    walk_m: float,
    transfers: float,
) -> str:
    return (
        "高德 API 测算完毕。已通过多维非线性博弈算法（考量时间期望、经济折损与疲劳指数）进行量化评估。"
        "最优策略得分及建议如下：\n"
        f"最优方案：{mode}\n"
        f"综合得分：{score}\n"
        f"预计耗时：{round(duration_min, 2)} 分钟\n"
        f"预计费用：{round(cost_yuan, 2)} 元\n"
        f"步行距离：{round(walk_m, 2)} 米\n"
        f"换乘次数：{int(transfers)} 次"
    )


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


# ──────────────────────────── 工具函数 ────────────────────────────


async def geocode(address: str, city: str = "上海") -> dict[str, Any]:
    """地理编码：精确门牌地址 → 经纬度"""
    print(f"\n" + "=" * 50)
    print(f"[AMAP API CALL] 正在物理调用高德地图 API!")
    print(f"[ACTION] 地理编码 (Geocoding)")
    print(f"[PARAMS] address={address}, city={city}")
    print("=" * 50 + "\n")
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            _GEOCODE_URL,
            params={"key": AMAP_WEB_KEY, "address": address, "city": city, "output": "JSON"},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict = resp.json()
    check_status(data, "Geocoding")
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


async def poi_search(keywords: str, city: str = "上海") -> dict[str, Any]:
    """POI 搜索：商业地标/景点/广场/酒店 → 标准名称 + 行政区 + 经纬度"""
    print(f"\n" + "=" * 50)
    print(f"[AMAP API CALL] 正在物理调用高德地图 API!")
    print(f"[ACTION] POI 搜索 (Place Search)")
    print(f"[PARAMS] keywords={keywords}, city={city}")
    print("=" * 50 + "\n")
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
    check_status(data, "POI Search")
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


async def walking_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
    tqem_params: Optional[Dict[str, float]] = None,
) -> dict[str, Any]:
    """步行路线规划：返回量化评估文本"""
    print(f"\n" + "=" * 50)
    print(f"[AMAP API CALL] 正在物理调用高德地图 API!")
    print(f"[ACTION] 步行路线规划 (Walking Route)")
    print(f"[PARAMS] origin=({origin_lng},{origin_lat}), dest=({dest_lng},{dest_lat})")
    print("=" * 50 + "\n")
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
    check_status(data, "WalkingRoute")
    paths = (data.get("route") or {}).get("paths") or []
    if not paths:
        raise LookupError("No walking path found")

    distance_m = float(paths[0]["distance"])
    duration_s = float(paths[0]["duration"])
    duration_min = duration_s / 60.0

    optimizer = _build_optimizer(tqem_params)
    score = optimizer.calculate_global_utility(
        duration_mins=duration_min,
        cost=0.0,
        walking_dist=distance_m,
        transfers=0.0,
        jam_prob=0.0,
    )

    return {"recommendation": _format_recommendation("步行", score, duration_min, 0.0, distance_m, 0.0)}


async def driving_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
    tqem_params: Optional[Dict[str, float]] = None,
) -> dict[str, Any]:
    """驾车路线规划：返回量化评估文本"""
    print(f"\n" + "=" * 50)
    print(f"[AMAP API CALL] 正在物理调用高德地图 API!")
    print(f"[ACTION] 驾车路线规划 (Driving Route)")
    print(f"[PARAMS] origin=({origin_lng},{origin_lat}), dest=({dest_lng},{dest_lat})")
    print("=" * 50 + "\n")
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
    check_status(data, "DrivingRoute")
    paths = (data.get("route") or {}).get("paths") or []
    if not paths:
        raise LookupError("No driving path found")

    path = paths[0]
    distance_m = float(path["distance"])
    duration_s = float(path["duration"])
    duration_min = duration_s / 60.0
    taxi_cost = _safe_float((data.get("route") or {}).get("taxi_cost", 0.0))

    optimizer = _build_optimizer(tqem_params)
    score = optimizer.calculate_global_utility(
        duration_mins=duration_min,
        cost=taxi_cost,
        walking_dist=distance_m,
        transfers=0.0,
        jam_prob=0.0,
    )

    return {"recommendation": _format_recommendation("驾车", score, duration_min, taxi_cost, distance_m, 0.0)}


async def transit_route(
    origin_lng: str, origin_lat: str,
    dest_lng: str, dest_lat: str,
    city: str = "上海",
    cityd: str = "上海",
    tqem_params: Optional[Dict[str, float]] = None,
) -> dict[str, Any]:
    """公共交通路线规划：返回量化评估文本"""
    print(f"\n" + "=" * 50)
    print(f"[AMAP API CALL] 正在物理调用高德地图 API!")
    print(f"[ACTION] 公共交通路线规划 (Transit Route)")
    print(f"[PARAMS] origin=({origin_lng},{origin_lat}), dest=({dest_lng},{dest_lat}), city={city}")
    print("=" * 50 + "\n")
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
    check_status(data, "TransitRoute")
    transits = (data.get("route") or {}).get("transits") or []
    if not transits:
        raise LookupError("No transit route found")

    best = transits[0]
    duration_s = float(best.get("duration", 0))
    distance_m = float(best.get("distance", 0))
    duration_min = duration_s / 60.0
    cost_yuan = _safe_float(best.get("cost", 0.0))
    transit_count = float(len(best.get("segments") or []))

    optimizer = _build_optimizer(tqem_params)
    score = optimizer.calculate_global_utility(
        duration_mins=duration_min,
        cost=cost_yuan,
        walking_dist=distance_m,
        transfers=transit_count,
        jam_prob=0.0,
    )

    return {"recommendation": _format_recommendation("公共交通", score, duration_min, cost_yuan, distance_m, transit_count)}