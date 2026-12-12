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
                                max_route_pairs: int = 18) -> dict:
    """Search actual TAGO departures for both directions using saved facility IDs.

    Uses the same station/terminal pairing design as Colab Cells 154-157.
    The function limits route-pair calls to keep API usage bounded.
    """
    from datetime import date, datetime, time as clock_time

    if travelers < 1:
        raise ValueError("여행 인원은 1명 이상이어야 합니다.")
    if origin_city not in city_transport_index:
        raise KeyError(f"출발 지역 교통시설 정보가 없습니다: {origin_city}")
    if destination_city not in city_transport_index:
        raise KeyError(f"도착 지역 교통시설 정보가 없습니다: {destination_city}")
    date.fromisoformat(departure_date)
    date.fromisoformat(return_date)

    policy = policy or {}
    windows = {
        "outbound": (
            clock_time.fromisoformat(policy.get("earliest_departure", "06:00")),
            clock_time.fromisoformat(policy.get("latest_destination_arrival", "14:00")),
            departure_date,
        ),
        "inbound": (
            clock_time.fromisoformat(policy.get("earliest_return_departure", "16:00")),
            clock_time.fromisoformat(policy.get("latest_home_arrival", "23:59")),
            return_date,
        ),
    }
    origin_facilities = city_transport_index[origin_city]
    destination_facilities = city_transport_index[destination_city]
    all_options = {"outbound": [], "inbound": []}
    errors = []
    calls = 0

    for direction in ("outbound", "inbound"):
        dep_city_facilities, arr_city_facilities = (
            (origin_facilities, destination_facilities)
            if direction == "outbound"
            else (destination_facilities, origin_facilities)
        )
        travel_date = windows[direction][2]
        earliest, latest = windows[direction][0], windows[direction][1]
        pair_tasks = []
        for service in ("train", "express_bus", "intercity_bus"):
            dep_items = dep_city_facilities.get(service, [])
            arr_items = arr_city_facilities.get(service, [])
            for dep in dep_items:
                for arr in arr_items:
                    if str(dep.get("id")) != str(arr.get("id")):
                        pair_tasks.append((service, dep, arr))
        pair_tasks = pair_tasks[:max_route_pairs]

        for service, dep, arr in pair_tasks:
            try:
                key = _get_tago_key(service, secrets)
                rows = _fetch_tago_route(
                    service, dep["id"], arr["id"],
                    date.fromisoformat(travel_date).strftime("%Y%m%d"), key,
                )
                calls += 1
                for row in rows:
                    option = _normalize_tago_schedule(
                        row, service,
                        date.fromisoformat(travel_date).strftime("%Y%m%d"),
                        dep.get("name", ""), arr.get("name", ""),
                    )
                    if option is None:
                        continue
                    dep_dt = datetime.fromisoformat(option["departure_time"])
                    arr_dt = datetime.fromisoformat(option["arrival_time"])
                    if dep_dt.date() != date.fromisoformat(travel_date):
                        continue
                    if arr_dt.date() != date.fromisoformat(travel_date):
                        continue
                    if dep_dt.time() < earliest or arr_dt.time() > latest:
                        continue
                    option.update({
                        "direction": direction,
                        "travelers": travelers,
                        "total_price": option["price"] * travelers,
                        "price_status": "실제 요청 날짜 조회 운임",
                        "departure_id": dep["id"],
                        "arrival_id": arr["id"],
                    })
                    all_options[direction].append(option)
            except Exception as exc:
                errors.append({
                    "direction": direction,
                    "service": service,
                    "departure": dep.get("name"),
                    "arrival": arr.get("name"),
                    "error": str(exc),
                })

    for direction in all_options:
        unique = {}
        for option in all_options[direction]:
            key = (option["id"], option["departure_time"], option["arrival_time"], option["price"])
            unique[key] = option
        all_options[direction] = sorted(
            unique.values(),
            key=lambda x: (x["price"], x["duration_min"], x["departure_time"]),
        )

    return {
        "outbound": all_options["outbound"],
        "inbound": all_options["inbound"],
        "errors": errors,
        "api_route_calls": calls,
        "origin_city": origin_city,
        "destination_city": destination_city,
        "travelers": travelers,
    }
