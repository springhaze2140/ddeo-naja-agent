"""Build a directed attraction graph with ODsay transit edges and walking fallbacks."""
from __future__ import annotations
from itertools import permutations
from .odsay import search_public_transport_path
from .graph import build_walking_edge, optimize_visit_order, build_itinerary


def _best_odsay_edge(start: dict, end: dict, api_key: str | None = None) -> dict | None:
    result = search_public_transport_path(
        float(start["longitude"]), float(start["latitude"]),
        float(end["longitude"]), float(end["latitude"]), api_key=api_key,
    )
    if not result:
        return None
    valid = []
    for path in result.get("path", []):
        info = path.get("info", {})
        try:
            duration = int(info.get("totalTime"))
        except (TypeError, ValueError):
            continue
        if duration <= 0:
            continue
        valid.append({
            "duration_min": duration,
            "price": int(info["payment"]) if info.get("payment") is not None else None,
            "walk_distance_m": info.get("totalWalk"),
            "transfer_count": max(0, int(info.get("busTransitCount") or 0)
                                  + int(info.get("subwayTransitCount") or 0) - 1),
            "sub_paths": path.get("subPath", []),
            "source": "ODsay",
            "estimated": False,
        })
    return min(valid, key=lambda x: x["duration_min"]) if valid else None


def build_attraction_graph(vertices: list[dict], api_key: str | None = None,
                           max_vertices: int = 6) -> tuple[dict, list[dict]]:
    if len(vertices) < 2:
        raise ValueError("경로 최적화에는 관광지가 최소 2곳 필요합니다.")
    if len(vertices) > max_vertices:
        raise ValueError(f"한 번에 최대 {max_vertices}곳까지 경로를 최적화할 수 있습니다.")
    graph = {v["id"]: {} for v in vertices}
    errors = []
    for start, end in permutations(vertices, 2):
        if not all(start.get(k) is not None for k in ("latitude", "longitude")):
            errors.append({"start": start["name"], "end": end["name"], "error": "출발지 좌표 없음"})
            continue
        if not all(end.get(k) is not None for k in ("latitude", "longitude")):
            errors.append({"start": start["name"], "end": end["name"], "error": "도착지 좌표 없음"})
            continue
        try:
            edge = _best_odsay_edge(start, end, api_key)
            if edge is None:
                edge = build_walking_edge(start, end)
            if edge is not None:
                graph[start["id"]][end["id"]] = edge
        except Exception as exc:
            errors.append({"start": start["name"], "end": end["name"],
                           "error": f"{type(exc).__name__}: {exc}"})
            walking = build_walking_edge(start, end)
            if walking is not None:
                graph[start["id"]][end["id"]] = walking
    return graph, errors


def optimize_selected_attractions(vertices: list[dict], start_id: str,
                                  api_key: str | None = None,
                                  travelers: int = 1) -> dict:
    graph, errors = build_attraction_graph(vertices, api_key=api_key)
    result = optimize_visit_order(graph, vertices, start_id)
    itinerary = build_itinerary(result, graph, vertices, travelers) if result["success"] else None
    return {"graph": graph, "errors": errors, "result": result, "itinerary": itinerary}
