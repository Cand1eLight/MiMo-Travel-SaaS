from __future__ import annotations

import asyncio
import sys
from typing import Final

import httpx
from dotenv import load_dotenv
import os

AMAP_WEB_KEY: str | None = None
_GEOCODE_URL: Final = 'https://restapi.amap.com/v3/geocode/geo'
_WALK_URL: Final = 'https://restapi.amap.com/v3/direction/walking'
_DRIVE_URL: Final = 'https://restapi.amap.com/v3/direction/driving'
_TIMEOUT: Final = 10.0


def _red(msg: str) -> None:
    print(f'\033[91m[ERROR] {msg}\033[0m', file=sys.stderr)


def _check_status(data: dict, api_name: str) -> None:
    if data.get('status') != '1':
        info = data.get('info', 'unknown')
        raise RuntimeError(f"{api_name} failed - status={data.get('status')}, info={info}")


async def geocode(client: httpx.AsyncClient, address: str) -> tuple[str, str]:
    resp = await client.get(
        _GEOCODE_URL,
        # 【物理修改】在这里强行加入 city 参数，锁定搜索范围
        params={'key': AMAP_WEB_KEY, 'address': address, 'city': '上海', 'output': 'JSON'},
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    data: dict = resp.json()
    _check_status(data, 'Geocoding')
    geocodes = data.get('geocodes') or []
    if not geocodes:
        raise LookupError(f"No geocode result for '{address}'")
    location: str = geocodes[0]['location']
    lng, lat = location.split(',')
    return lng.strip(), lat.strip()


async def walking_route(
    client: httpx.AsyncClient,
    origin: tuple[str, str],
    destination: tuple[str, str],
) -> tuple[int, int]:
    params = {
        'key': AMAP_WEB_KEY,
        'origin': f'{origin[0]},{origin[1]}',
        'destination': f'{destination[0]},{destination[1]}',
        'output': 'JSON',
    }
    resp = await client.get(_WALK_URL, params=params, timeout=_TIMEOUT)
    resp.raise_for_status()
    data: dict = resp.json()
    _check_status(data, 'WalkingRoute')
    route = data.get('route') or {}
    paths = route.get('paths') or []
    if not paths:
        raise LookupError('No walking path found')
    distance_m = int(paths[0]['distance'])
    duration_s = int(paths[0]['duration'])
    return distance_m, duration_s


async def driving_route(
    client: httpx.AsyncClient,
    origin: tuple[str, str],
    destination: tuple[str, str],
) -> tuple[int, int]:
    params = {
        'key': AMAP_WEB_KEY,
        'origin': f'{origin[0]},{origin[1]}',
        'destination': f'{destination[0]},{destination[1]}',
        'output': 'JSON',
    }
    resp = await client.get(_DRIVE_URL, params=params, timeout=_TIMEOUT)
    resp.raise_for_status()
    data: dict = resp.json()
    _check_status(data, 'DrivingRoute')
    route = data.get('route') or {}
    paths = route.get('paths') or []
    if not paths:
        raise LookupError('No driving path found')
    distance_m = int(paths[0]['distance'])
    duration_s = int(paths[0]['duration'])
    return distance_m, duration_s


async def main() -> None:
    global AMAP_WEB_KEY
    load_dotenv()
    AMAP_WEB_KEY = os.getenv('AMAP_WEB_KEY')
    if not AMAP_WEB_KEY:
        _red('AMAP_WEB_KEY is not set in environment / .env file')
        sys.exit(1)

# 提高精确度，杜绝同名坐标偏移
    origin_name = '上海市虹口区白玉兰广场'
    dest_name = '上海市浦东新区陆家嘴'

    try:
        async with httpx.AsyncClient() as client:
            (o_lng, o_lat), (d_lng, d_lat) = await asyncio.gather(
                geocode(client, origin_name),
                geocode(client, dest_name),
            )

            print(f'📍 {origin_name}  ->  {o_lng}, {o_lat}')
            print(f'📍 {dest_name}  ->  {d_lng}, {d_lat}')
            print('-' * 48)

            walk_task = walking_route(client, (o_lng, o_lat), (d_lng, d_lat))
            drive_task = driving_route(client, (o_lng, o_lat), (d_lng, d_lat))
            (walk_dist, walk_dur), (drive_dist, drive_dur) = await asyncio.gather(
                walk_task, drive_task
            )

        def fmt_dur(seconds: int) -> str:
            m, s = divmod(seconds, 60)
            return f'{m}min {s}s' if m else f'{s}s'

        print(f'🚶 Walking : {walk_dist} m  /  {fmt_dur(walk_dur)}')
        print(f'🚗 Driving : {drive_dist} m  /  {fmt_dur(drive_dur)}')
        print('')
        print('✅ Amap MVP connectivity test passed.')

    except httpx.TimeoutException:
        _red('Network request timed out.')
        sys.exit(1)
    except RuntimeError as exc:
        _red(str(exc))
        sys.exit(1)
    except Exception as exc:
        _red(f'Unexpected error: {exc}')
        sys.exit(1)


if __name__ == '__main__':
    asyncio.run(main())
