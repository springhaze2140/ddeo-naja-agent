"""Restaurant and priced-menu catalog ported from Colab Cells 215-218."""
from __future__ import annotations
import re
from typing import Any

VALID_FOOD_CATEGORIES = ["한식", "중식", "일식", "양식", "기타요식업"]
INVALID_MENU_PATTERNS = [
    r"주류", r"소주", r"맥주", r"와인", r"막걸리",
    r"음료", r"콜라", r"사이다", r"커피", r"차",
]


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def is_valid_meal_menu(menu: dict) -> bool:
    name = clean_text(menu.get("name"))
    price = menu.get("price")
    if not name or not isinstance(price, (int, float)) or price <= 0:
        return False
    return not any(re.search(p, name, flags=re.IGNORECASE) for p in INVALID_MENU_PATTERNS)


def build_food_catalog(destination_id: str, regional_price_data: dict) -> list[dict]:
    restaurants = regional_price_data.get(destination_id, {}).get("food", [])
    food_index = {}
    for restaurant in restaurants:
        category = restaurant.get("category", "")
        if category not in VALID_FOOD_CATEGORIES:
            continue
        for menu in restaurant.get("menus", []):
            if not is_valid_meal_menu(menu):
                continue
            menu_name = clean_text(menu.get("name"))
            item_id = f"{restaurant.get('id')}_{menu_name}"
            food_index[item_id] = {
                "id": item_id,
                "business_id": restaurant.get("id"),
                "restaurant_name": clean_text(restaurant.get("name")),
                "menu_name": menu_name,
                "cuisine_type": category,
                "address": restaurant.get("address", ""),
                "price": int(menu["price"]),
                "price_source": menu.get("price_source") or "등록 가격",
                "business_source": restaurant.get("source") or "행정안전부 착한가격업소",
                "is_estimate": False,
                "destination_id": destination_id,
            }
    return list(food_index.values())


def filter_food_catalog(catalog: list[dict], restaurant_keyword: str | None = None,
                        menu_keyword: str | None = None, cuisine_type: str | None = None,
                        min_price: int | None = None, max_price: int | None = None) -> list[dict]:
    results = []
    for item in catalog:
        if restaurant_keyword and restaurant_keyword.casefold() not in item["restaurant_name"].casefold():
            continue
        if menu_keyword and menu_keyword.casefold() not in item["menu_name"].casefold():
            continue
        if cuisine_type and cuisine_type != "전체" and item["cuisine_type"] != cuisine_type:
            continue
        if min_price is not None and item["price"] < min_price:
            continue
        if max_price is not None and item["price"] > max_price:
            continue
        results.append(item)
    return sorted(results, key=lambda x: (x["price"], x["restaurant_name"], x["menu_name"]))
