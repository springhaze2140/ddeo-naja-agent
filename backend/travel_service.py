"""Application-level catalog assembly using the migrated Colab data contracts."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .data_loader import load_application_data
from .attractions import build_attraction_catalog
from .restaurants import build_food_catalog
from .accommodation import build_accommodation_catalog


REGION_ALIASES = {
    "강원도": "강원특별자치도",
    "전라북도": "전북특별자치도",
    "전북": "전북특별자치도",
    "전라남도": "전남광주통합특별시",
}


def normalize_region_name(name: str) -> str:
    name = str(name or "").strip()
    return REGION_ALIASES.get(name, name)


def build_business_region_index(businesses: list[dict]) -> dict:
    index = defaultdict(list)
    for business in businesses:
        index[(business.get("province", ""), business.get("city", ""))].append(business)
    return dict(index)


def get_regional_businesses(destination: dict, business_index: dict) -> list[dict]:
    province = normalize_region_name(destination.get("province"))
    city = destination.get("city", "")
    found = {}
    for (province_name, city_name), businesses in business_index.items():
        if normalize_region_name(province_name) != province:
            continue
        if city_name != city and not city_name.startswith(city + " "):
            continue
        for business in businesses:
            found[str(business["id"])] = business
    return list(found.values())


def assemble_destination_catalogs(data: dict, destination_id: str,
                                  trip_conditions: dict,
                                  season: str = "offseason") -> dict:
    """Build attraction, food, and room candidate catalogs for one registered city."""
    registry_item = next(
        (x for x in data["registry"] if str(x["destination_id"]) == str(destination_id)),
        None,
    )
    if registry_item is None:
        raise KeyError(f"Unknown destination_id: {destination_id}")

    attractions = build_attraction_catalog(
        destination_id=destination_id,
        regional_tour_data=data["regional_tour_data"],
        destination_profile_inputs=data["destination_profile_inputs"],
        destination_profiles=data["destination_profiles"],
        tour_detail_cache=data.get("tour_detail_cache", {}),
    )

    # Recreate Cell 131's province/city matching and Cell 215's regional price input.
    food_index = build_business_region_index(data["food_price_data"])
    stay_index = build_business_region_index(data["stay_price_data"])
    regional_food = get_regional_businesses(registry_item, food_index)
    regional_stay = get_regional_businesses(registry_item, stay_index)
    regional_price_data = {
        destination_id: {"food": regional_food, "stay": regional_stay}
    }

    food_catalog = build_food_catalog(destination_id, regional_price_data)
    accommodation_catalog = build_accommodation_catalog(
        destination_id,
        data["regional_room_records"],
        trip_conditions,
        season=season,
    )

    return {
        "destination": registry_item,
        "attractions": attractions,
        "food_businesses": regional_food,
        "food": food_catalog,
        "accommodations": accommodation_catalog,
        "counts": {
            "attractions": len(attractions),
            "food_businesses": len(regional_food),
            "food_menus": len(food_catalog),
            "accommodation_rooms": len(accommodation_catalog),
        },
    }


def load_and_prepare_destination(destination_id: str, trip_conditions: dict,
                                 data_dir: str | Path | None = None,
                                 season: str = "offseason") -> tuple[dict, dict]:
    data = load_application_data(data_dir)
    catalogs = assemble_destination_catalogs(
        data, destination_id, trip_conditions, season
    )
    return data, catalogs
