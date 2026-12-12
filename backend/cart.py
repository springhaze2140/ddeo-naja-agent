"""Travel cart and budget calculations ported from the Colab prototype."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
from typing import Any


def create_travel_cart(destination_id: str, destination_name: str, budget: int, travelers: int = 1) -> dict:
    if not destination_id:
        raise ValueError("destination_id is required")
    if budget <= 0:
        raise ValueError("budget must be greater than zero")
    if travelers < 1:
        raise ValueError("travelers must be at least one")
    return {
        "cart_id": str(uuid4()),
        "destination_id": destination_id,
        "destination_name": destination_name,
        "budget": int(budget),
        "travelers": int(travelers),
        "items": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def add_cart_item(cart: dict, name: str, category: str, price: int, quantity: int = 1,
                  source: str = "user_input", is_estimate: bool = False,
                  metadata: dict | None = None, slot: str | None = None) -> dict:
    if price is None or price < 0:
        raise ValueError("A non-negative, verified price is required")
    if quantity < 1:
        raise ValueError("quantity must be at least one")
    if slot:
        cart["items"] = [x for x in cart["items"] if x.get("slot") != slot]
    item = {
        "item_id": str(uuid4()), "name": name, "category": category,
        "unit_price": int(price), "quantity": int(quantity),
        "total_price": int(price) * int(quantity), "source": source,
        "is_estimate": bool(is_estimate), "metadata": metadata or {},
        "slot": slot, "added_at": datetime.now(timezone.utc).isoformat(),
    }
    cart["items"].append(item)
    return item


def add_or_update_cart_item(cart: dict, name: str, category: str, price: int,
                            quantity: int = 1, source: str = "user_input",
                            is_estimate: bool = False, metadata: dict | None = None,
                            slot: str | None = None) -> dict:
    if price is None or price < 0:
        raise ValueError("A non-negative, verified price is required")
    if quantity < 1:
        raise ValueError("quantity must be at least one")
    if slot:
        cart["items"] = [x for x in cart["items"] if x.get("slot") != slot]
    else:
        existing = next((x for x in cart["items"]
                         if x["category"] == category and x["name"] == name
                         and x.get("slot") is None), None)
        if existing:
            existing["quantity"] += int(quantity)
            existing["total_price"] = existing["unit_price"] * existing["quantity"]
            return existing
    return add_cart_item(cart, name, category, price, quantity, source,
                         is_estimate, metadata, slot)


def remove_cart_item(cart: dict, item_id: str) -> bool:
    before = len(cart["items"])
    cart["items"] = [x for x in cart["items"] if x["item_id"] != item_id]
    return len(cart["items"]) < before


def update_cart_quantity(cart: dict, item_id: str, quantity: int) -> dict:
    if quantity < 1:
        raise ValueError("quantity must be at least one")
    for item in cart["items"]:
        if item["item_id"] == item_id:
            item["quantity"] = int(quantity)
            item["total_price"] = item["unit_price"] * int(quantity)
            return item
    raise KeyError(item_id)


def clear_travel_cart(cart: dict) -> None:
    cart["items"] = []


def calculate_cart_budget(cart: dict) -> dict:
    totals = Counter()
    for item in cart["items"]:
        totals[item["category"]] += int(item["total_price"])
    spent = sum(totals.values())
    budget = int(cart["budget"])
    return {
        "budget": budget,
        "total_cost": spent,
        "remaining_budget": budget - spent,
        "usage_rate": round(spent / budget * 100, 1) if budget else 0,
        "within_budget": spent <= budget,
        "exceeded_amount": max(0, spent - budget),
        "category_totals": dict(totals),
        "item_count": len(cart["items"]),
        "estimated_item_count": sum(bool(x.get("is_estimate")) for x in cart["items"]),
    }


def get_cart_items_by_category(cart: dict, category: str) -> list[dict]:
    return [x for x in cart["items"] if x["category"] == category]
