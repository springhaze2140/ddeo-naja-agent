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
