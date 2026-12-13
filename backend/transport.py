"""TAGO transport-option filtering ported from Colab Cell 206."""
from __future__ import annotations
from datetime import date, datetime, time


def build_transport_options(regional_transport_options: dict, destination_id: str,
                            direction: str, conditions: dict) -> list[dict]:
    if direction not in {"outbound", "inbound"}:
        raise ValueError("direction must be outbound or inbound")
    raw = regional_transport_options.get(destination_id, {}).get(direction, [])
    expected_date = date.fromisoformat(
        conditions["departure_date"] if direction == "outbound" else conditions["return_date"]
    )
    policy = conditions.get("transport_policy", {})
    if direction == "outbound":
        earliest = policy.get("earliest_departure", "06:00")
        latest = policy.get("latest_destination_arrival", "14:00")
    else:
        earliest = policy.get("earliest_return_departure", "16:00")
        latest = policy.get("latest_home_arrival", "23:59")
    earliest, latest = time.fromisoformat(earliest), time.fromisoformat(latest)
    travelers = int(conditions["travelers"])
    results, seen = [], set()
    for option in raw:
        if option.get("is_reference", False) or not option.get("usable_for_booking", True):
            continue
        try:
            dep = datetime.fromisoformat(option["departure_time"])
            arr = datetime.fromisoformat(option["arrival_time"])
        except (ValueError, TypeError, KeyError):
            continue
        if dep.date() != expected_date or arr.date() != expected_date:
            continue
        if dep.time() < earliest or arr.time() > latest:
            continue
        price = option.get("price")
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        key = (option.get("type"), option.get("id"), option["departure_time"], option["arrival_time"])
        if key in seen:
            continue
        seen.add(key)
        results.append({
            **option, "direction": direction, "destination_id": destination_id,
            "travelers": travelers, "total_price": int(price) * travelers,
            "price_status": "실제 요청 날짜 조회 운임",
        })
    return sorted(results, key=lambda x: (x["departure_time"], x["price"]))


# TAGO live schedule search -------------------------------------------------

import math
import re
import time as time_module
from functools import lru_cache
from urllib.parse import unquote

import requests

TAGO_BASE = "https://apis.data.go.kr/1613000"
TAGO_SCHEDULE_ENDPOINTS = {
    "train": {
        "service": "train",
        "api_service": "TrainInfo",
        "endpoint": "GetStrtpntAlocFndTrainInfo",
        "dep_param": "depPlaceId",
        "arr_param": "arrPlaceId",
    },
    "express_bus": {
        "service": "express_bus",
        "api_service": "ExpBusInfo",
        "endpoint": "GetStrtpntAlocFndExpbusInfo",
        "dep_param": "depTerminalId",
        "arr_param": "arrTerminalId",
    },
    "intercity_bus": {
        "service": "intercity_bus",
        "api_service": "SuburbsBusInfo",
        "endpoint": "GetStrtpntAlocFndSuberbsBusInfo",
        "dep_param": "depTerminalId",
        "arr_param": "arrTerminalId",
    },
}
TAGO_BOOKING_URLS = {
    "train": "https://www.korail.com/",
    "express_bus": "https://www.kobus.co.kr/",
    "intercity_bus": "https://txbus.t-money.co.kr/",
}
_TRANSPORT_MEMORY_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_TRANSPORT_CACHE_TTL = 6 * 60 * 60


def _get_tago_key(service: str, secrets: dict | None = None) -> str:
    import os
    secrets = secrets or {}
    key_names = {
        "train": "TAGO_TRAIN_API_KEY",
        "express_bus": "TAGO_EXPRESS_BUS_API_KEY",
        "intercity_bus": "TAGO_INTERCITY_BUS_API_KEY",
    }
    key = os.getenv(key_names[service]) or secrets.get(key_names[service])
    if not key:
        raise RuntimeError(f"{key_names[service]}가 Streamlit Secrets에 등록되지 않았습니다.")
    return unquote(str(key).strip())


def _parse_tago_datetime(value: object) -> datetime | None:
    from datetime import datetime
    import pandas as pd
    text = str(value or "").strip()
    fmt = "%Y%m%d%H%M%S" if len(text) == 14 else "%Y%m%d%H%M" if len(text) == 12 else None
    if not fmt:
        return None
    try:
        return datetime.strptime(text, fmt)
    except ValueError:
        return None


def _fetch_tago_route(service: str, dep_id: str, arr_id: str,
                      travel_date: str, api_key: str) -> list[dict]:
    cache_key = (service, str(dep_id), str(arr_id), travel_date)
    now = time_module.time()
    cached = _TRANSPORT_MEMORY_CACHE.get(cache_key)
    if cached and now - cached[0] < _TRANSPORT_CACHE_TTL:
        return cached[1]

    cfg = TAGO_SCHEDULE_ENDPOINTS[service]
    url = f"{TAGO_BASE}/{cfg['api_service']}/{cfg['endpoint']}"
    rows: list[dict] = []
    page = 1
    while page <= 20:
        params = {
            "serviceKey": api_key,
            "_type": "json",
            "numOfRows": 100,
            "pageNo": page,
            cfg["dep_param"]: str(dep_id),
            cfg["arr_param"]: str(arr_id),
            "depPlandTime": travel_date,
        }
        try:
            response = requests.get(url, params=params, timeout=25)
            response.raise_for_status()
            payload = response.json().get("response", {})
        except (requests.RequestException, ValueError, AttributeError) as exc:
            raise RuntimeError(f"TAGO {service} 조회 실패: {type(exc).__name__}") from exc

        header = payload.get("header", {})
        result_code = str(header.get("resultCode", ""))
        if result_code not in {"0", "00", "0000"}:
            raise RuntimeError(f"TAGO {service} API 오류: {header.get('resultMsg', result_code)}")

        body = payload.get("body") or {}
        items = body.get("items") or {}
        page_rows = items.get("item", []) if isinstance(items, dict) else []
        if isinstance(page_rows, dict):
            page_rows = [page_rows]
        page_rows = page_rows or []
        rows.extend(page_rows)
        total = int(body.get("totalCount") or len(rows))
        if len(rows) >= total or not page_rows:
            break
        page += 1
        time_module.sleep(0.15)

    _TRANSPORT_MEMORY_CACHE[cache_key] = (now, rows)
    return rows


def _normalize_tago_schedule(row: dict, service: str, travel_date: str,
                             dep_name: str, arr_name: str) -> dict | None:
    if service == "train":
        dep_time = _parse_tago_datetime(row.get("depplandtime"))
        arr_time = _parse_tago_datetime(row.get("arrplandtime"))
        price = row.get("adultcharge")
        grade = row.get("traingradename") or "열차"
        route_id = row.get("trainno")
    else:
        dep_time = _parse_tago_datetime(row.get("depPlandTime"))
        arr_time = _parse_tago_datetime(row.get("arrPlandTime"))
        price = row.get("charge")
        grade = row.get("gradeNm") or "버스"
        route_id = row.get("routeId") or row.get("routeNm")

    try:
        price = int(price)
    except (TypeError, ValueError):
        return None
    if dep_time is None or arr_time is None or price <= 0 or arr_time <= dep_time:
        return None
    duration = math.ceil((arr_time - dep_time).total_seconds() / 60)
    return {
        "id": f"{service}_{route_id}_{dep_time:%Y%m%d%H%M%S}",
        "type": service,
        "grade": str(grade),
        "departure": dep_name,
        "arrival": arr_name,
        "departure_time": dep_time.isoformat(),
        "arrival_time": arr_time.isoformat(),
        "duration_min": duration,
        "price": price,
        "travel_date": travel_date,
        "schedule_date": dep_time.strftime("%Y%m%d"),
        "is_reference": False,
        "price_source": "TAGO 실시간 요청 날짜 조회",
        "booking_url": TAGO_BOOKING_URLS[service],
    }


def search_round_trip_transport(city_transport_index: dict, origin_city: str,
                                destination_city: str, departure_date: str,
                                return_date: str, travelers: int,
                                secrets: dict | None = None,
                                policy: dict | None = None,
                                max_route_pairs: int = 18,
                                data_dir: str | None = None) -> dict:
    """Colab Cells 154-165: paired TAGO search, disk cache, route history and reference fares."""
    import json
    from pathlib import Path
    from .tago_collection import search_with_reference
    if travelers < 1:
        raise ValueError("여행 인원은 1명 이상이어야 합니다.")
    conditions = {
        "departure_date": departure_date,
        "return_date": return_date,
        "travelers": int(travelers),
        "transport_policy": policy or {},
    }
    cache = {}
    cache_path = route_path = None
    if data_dir:
        root = Path(data_dir)
        cache_path = root / "transport_schedule_cache.json"
        route_path = root / "transport_route_index.json"
        try: cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): cache = {}
    result = search_with_reference(
        city_transport_index, origin_city, destination_city,
        conditions, cache, allow_reference=True, max_route_pairs=max_route_pairs,
    )
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        route_index = {}
        if route_path and route_path.exists():
            try: route_index = json.loads(route_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError): route_index = {}
        for direction in ("outbound", "inbound"):
            for option in result[direction] + result["reference"][direction]:
                service=option["type"]; dep=option.get("departure_id"); arr=option.get("arrival_id")
                if dep is None or arr is None: continue
                key="|".join((service,str(dep),str(arr)))
                record=route_index.setdefault(key,{"service":service,"departure_id":str(dep),"arrival_id":str(arr),"successful_dates":[],"empty_dates":[]})
                checked=option.get("schedule_date", option.get("reference_date", ""))
                bucket="successful_dates"
                if checked and checked not in record[bucket]: record[bucket].append(checked)
        route_path.write_text(json.dumps(route_index, ensure_ascii=False), encoding="utf-8")
    for direction in ("outbound", "inbound"):
        for option in result[direction] + result["reference"][direction]:
            option["direction"] = direction
            option["travelers"] = int(travelers)
            option["total_price"] = int(option["price"]) * int(travelers)
            option.setdefault("departure_id", None)
            option.setdefault("arrival_id", None)
    result.update({
        "origin_city": origin_city,
        "destination_city": destination_city,
        "travelers": int(travelers),
        "api_route_calls": sum(1 for x in result.get("errors", [])) + sum(1 for d in ("outbound", "inbound") for x in result[d] if not x.get("is_reference")),
    })
    return result
