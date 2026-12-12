"""0/1 Knapsack optimizer for priced meal options."""
from __future__ import annotations
from typing import Any


def solve_01_knapsack(candidates: list[dict], budget: int) -> dict:
    if budget < 0:
        raise ValueError("budget cannot be negative")
    if any(int(x["weight"]) < 0 for x in candidates):
        raise ValueError("candidate weights cannot be negative")
    n = len(candidates)
    dp = [[0] * (budget + 1) for _ in range(n + 1)]
    for i, item in enumerate(candidates, start=1):
        weight, value = int(item["weight"]), int(item["value"])
        for b in range(budget + 1):
            dp[i][b] = dp[i - 1][b]
            if weight <= b:
                dp[i][b] = max(dp[i][b], dp[i - 1][b - weight] + value)
    selected = []
    remaining = budget
    for i in range(n, 0, -1):
        if dp[i][remaining] != dp[i - 1][remaining]:
            item = candidates[i - 1]
            selected.append(item)
            remaining -= int(item["weight"])
    selected.reverse()
    total_cost = sum(int(x["weight"]) for x in selected)
    return {
        "selected_items": selected,
        "total_cost": total_cost,
        "total_utility": sum(int(x["value"]) for x in selected),
        "remaining_budget": budget - total_cost,
        "budget": budget,
        "dp_table": dp,
    }


def build_food_knapsack_candidates(catalog: list[dict], selected_food_ids: set[str],
                                   cuisine_scores: dict[str, int], travelers: int) -> list[dict]:
    if travelers < 1:
        raise ValueError("travelers must be at least one")
    candidates = []
    for food in catalog:
        if food["id"] in selected_food_ids:
            continue
        score = int(cuisine_scores.get(food["cuisine_type"], 3))
        if not 1 <= score <= 5:
            continue
        candidates.append({
            "id": food["id"],
            "name": food["menu_name"],
            "restaurant_name": food["restaurant_name"],
            "category": food["cuisine_type"],
            "weight": int(food["price"]) * travelers,
            "value": score * 10,
            "unit_price": int(food["price"]),
            "metadata": food,
        })
    return candidates
