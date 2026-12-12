"""Accommodation room filtering and stay-cost calculation from Colab Cells 208-209."""
from __future__ import annotations
import math
import re
from datetime import date, timedelta


def get_stay_dates(trip_conditions: dict) -> list[date]:
    start = date.fromisoformat(trip_conditions["departure_date"])
    end = date.fromisoformat(trip_conditions["return_date"])
    if end <= start:
        raise ValueError("return_date must be after departure_date")
    return [start + timedelta(days=i) for i in range((end - start).days)]


def get_room_price_key(stay_date: date, season: str = "offseason") -> str:
    if season not in {"offseason", "peak"}:
        raise ValueError("season must be offseason or peak")
    day_type = "weekend" if stay_date.weekday() in {4, 5} else "weekday"
    return f"{season}_{day_type}"


def calculate_room_stay_cost(room: dict, trip_conditions: dict,
                              season: str = "offseason") -> dict | None:
    if not room.get("has_price"):
        return None
    room_name = room.get("room_name", "")
    if re.search(r"도미토리|dormitory|침대당|1인당|대실", room_name, re.IGNORECASE):
        return None
    base_count, max_count = room.get("base_count"), room.get("max_count")
    if not base_count or base_count <= 0 or (max_count and max_count < base_count):
        return None
    travelers = int(trip_conditions["travelers"])
    if max_count and travelers > max_count:
        return None
    room_count = math.ceil(travelers / base_count)
    nightly_prices = []
    for stay_date in get_stay_dates(trip_conditions):
        price_key = get_room_price_key(stay_date, season)
        price = room.get("prices", {}).get(price_key)
        if price is None or price <= 0:
            return None
        nightly_prices.append({"date": stay_date.isoformat(), "price_key": price_key, "room_price": int(price)})
    total_cost = room_count * sum(x["room_price"] for x in nightly_prices)
    return {
        "contentid": room["contentid"], "accommodation_name": room["accommodation_name"],
        "room_name": room_name, "base_count": base_count, "max_count": max_count,
        "room_count": room_count, "nightly_prices": nightly_prices,
        "total_stay_cost": total_cost, "cost_per_person": total_cost / travelers,
        "source": "TourAPI 등록 객실 요금", "is_estimate": True,
    }


def build_accommodation_catalog(destination_id: str, regional_room_records: dict,
                                trip_conditions: dict, season: str = "offseason") -> list[dict]:
    rooms = regional_room_records.get(destination_id, [])
    facility_index = {}
    for room in rooms:
        result = calculate_room_stay_cost(room, trip_conditions, season)
        if result is None:
            continue
        candidate = {
            "id": f"{result['contentid']}_{result['room_name']}",
            "contentid": result["contentid"], "name": result["accommodation_name"],
            "room_name": result["room_name"], "base_count": result["base_count"],
            "max_count": result["max_count"], "room_count": result["room_count"],
            "price": result["total_stay_cost"], "price_source": result["source"],
            "is_estimate": True, "nights": len(result["nightly_prices"]),
            "total_price_per_person": result["cost_per_person"],
            "nightly_prices": result["nightly_prices"],
        }
        facility_index.setdefault(result["contentid"], []).append(candidate)
    results = [item for options in facility_index.values()
               for item in sorted(options, key=lambda x: x["price"])]
    return sorted(results, key=lambda x: x["price"])


def filter_accommodation_catalog(catalog: list[dict], max_price: int | None = None,
                                 min_capacity: int | None = None,
                                 keyword: str | None = None) -> list[dict]:
    results = []
    for item in catalog:
        if max_price is not None and item["price"] > max_price:
            continue
        if min_capacity is not None and item["base_count"] < min_capacity:
            continue
        if keyword and keyword.casefold() not in (item["name"] + item["room_name"]).casefold():
            continue
        results.append(item)
    return results
