"""Directed travel graph, Dijkstra, and exact fixed-start visit-order search."""
from __future__ import annotations
import heapq
import itertools
import math


def haversine_distance_m(a: dict, b: dict) -> float:
    lat1, lon1 = math.radians(float(a["latitude"])), math.radians(float(a["longitude"]))
    lat2, lon2 = math.radians(float(b["latitude"])), math.radians(float(b["longitude"]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371000 * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h))


def build_walking_edge(start: dict, end: dict, threshold_m: float = 700,
                       speed_kmh: float = 4.0, detour_factor: float = 1.3) -> dict | None:
    straight = haversine_distance_m(start, end)
    if straight > threshold_m:
        return None
    estimated_distance = straight * detour_factor
    duration = max(1, math.ceil(estimated_distance / (speed_kmh * 1000) * 60))
    return {
        "duration_min": duration, "price": 0,
        "walk_distance_m": int(estimated_distance), "transfer_count": 0,
        "sub_paths": [], "source": "straight_line_walking_estimate",
        "estimated": True,
    }


def dijkstra(graph: dict, start_id: str) -> tuple[dict, dict]:
    if start_id not in graph:
        raise KeyError(f"Unknown start vertex: {start_id}")
    distances = {node: math.inf for node in graph}
    previous = {node: None for node in graph}
    distances[start_id] = 0
    queue = [(0, start_id)]
    while queue:
        distance, current = heapq.heappop(queue)
        if distance > distances[current]:
            continue
        for neighbor, edge in graph[current].items():
            candidate = distance + int(edge["duration_min"])
            if candidate < distances[neighbor]:
                distances[neighbor] = candidate
                previous[neighbor] = current
                heapq.heappush(queue, (candidate, neighbor))
    return distances, previous


def reconstruct_path(previous: dict, target_id: str) -> list[str]:
    if target_id not in previous:
        raise KeyError(target_id)
    path, current = [], target_id
    while current is not None:
        path.append(current)
        current = previous[current]
    return list(reversed(path))


def optimize_visit_order(graph: dict, vertices: list[dict], start_id: str) -> dict:
    ids = [v["id"] for v in vertices]
    if len(ids) < 2:
        raise ValueError("At least two attractions are required")
    if len(ids) > 6:
        raise ValueError("At most six attractions are supported")
    if len(set(ids)) != len(ids):
        raise ValueError("Attraction IDs must be unique")
    if start_id not in graph:
        raise KeyError(start_id)
    remaining = [x for x in ids if x != start_id]
    best_route, best_cost, valid_count = None, math.inf, 0
    for order in itertools.permutations(remaining):
        route = [start_id, *order]
        cost, valid = 0, True
        for a, b in zip(route, route[1:]):
            edge = graph.get(a, {}).get(b)
            if edge is None:
                valid = False
                break
            cost += int(edge["duration_min"])
        if valid:
            valid_count += 1
            if cost < best_cost:
                best_route, best_cost = route, cost
    if best_route is None:
        return {"success": False, "route": [], "total_duration_min": None,
                "unvisited": ids, "valid_order_count": 0,
                "message": "No complete directed visit order exists for the selected attractions."}
    return {"success": True, "route": best_route,
            "total_duration_min": best_cost, "unvisited": [],
            "valid_order_count": valid_count,
            "message": "Minimum-time order found among valid fixed-start permutations."}


def build_itinerary(visit_result: dict, graph: dict, vertices: list[dict], travelers: int = 1) -> dict | None:
    if not visit_result.get("success"):
        return None
    if travelers < 1:
        raise ValueError("travelers must be at least one")
    index = {v["id"]: v for v in vertices}
    route = visit_result["route"]
    legs, total_time, fare_per_person, fare_complete = [], 0, 0, True
    for position, (a, b) in enumerate(zip(route, route[1:]), start=1):
        edge = graph[a][b]
        fare = edge.get("price")
        if fare is None:
            fare_complete = False
        elif fare_complete:
            fare_per_person += int(fare)
        total_time += int(edge["duration_min"])
        legs.append({
            "순서": position, "출발지": index[a]["name"], "도착지": index[b]["name"],
            "이동시간(분)": edge["duration_min"], "1인 운임": fare,
            "전체 운임": int(fare) * travelers if fare is not None else None,
            "환승횟수": edge.get("transfer_count", 0),
            "도보거리(m)": edge.get("walk_distance_m"),
            "이동방식": edge.get("source", "unknown"),
        })
    total = fare_per_person * travelers if fare_complete else None
    return {"itinerary": legs, "total_duration_min": total_time,
            "total_fare_per_person": fare_per_person if fare_complete else None,
            "total_fare": total, "travelers": travelers,
            "fare_complete": fare_complete}
