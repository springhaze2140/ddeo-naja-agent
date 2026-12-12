"""Attraction catalog, ranking, mood tags, and filters ported from Colab Cells 210-213."""
from __future__ import annotations
import re
from typing import Any

TOUR_CATEGORY_MAP = {
    "12": "관광지", "14": "문화시설", "15": "축제·행사",
    "25": "여행코스", "28": "레포츠",
}
MOOD_KEYWORDS = {
    "바다": ["해변", "해수욕장", "해안", "바다", "항구", "포구"],
    "자연·힐링": ["수목원", "숲", "공원", "산", "호수", "계곡"],
    "역사·문화": ["박물관", "유적", "문화재", "전통", "역사", "사찰", "향교"],
    "사진·감성": ["전망대", "전망", "포토", "예술", "미술관", "벽화"],
    "체험·액티비티": ["체험", "레포츠", "스포츠", "수상", "액티비티"],
}
NON_ATTRACTION_PATTERNS = {
    "편의시설": [r"화장실$", r"주차장$"],
    "교통시설": [r"여객터미널$", r"버스터미널$", r"버스정류장$"],
    "안내시설": [r"관광안내센터$", r"관광안내소$"],
}
ATTRACTION_WHITELIST = {"BTS 버스정류장"}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_coordinate(value: Any) -> float | None:
    try:
        number = float(value)
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def classify_recommendation_target(place: dict) -> dict:
    name = _clean(place.get("title") or place.get("name"))
    if name in ATTRACTION_WHITELIST:
        return {"recommendable": True, "exclusion_reason": ""}
    for category, patterns in NON_ATTRACTION_PATTERNS.items():
        if any(re.search(pattern, name) for pattern in patterns):
            return {"recommendable": False, "exclusion_reason": category}
    return {"recommendable": True, "exclusion_reason": ""}


def get_attraction_moods(place: dict) -> list[str]:
    category = place.get("category", "")
    name = _clean(place.get("name")).lower()
    matched = [
        mood for mood, keywords in MOOD_KEYWORDS.items()
        if any(keyword in name for keyword in keywords)
    ]
    if category == "레포츠":
        matched.append("체험·액티비티")
    if category == "문화시설":
        matched.append("역사·문화")
    return list(dict.fromkeys(matched or ["일반 관광"]))


def build_attraction_catalog(destination_id: str, regional_tour_data: dict,
                             destination_profile_inputs: dict,
                             destination_profiles: dict,\n                             tour_detail_cache: dict | None = None) -> list[dict]:
    raw_places = regional_tour_data.get(destination_id, [])
    profile_input = destination_profile_inputs.get(destination_id, {})
    profile = destination_profiles.get(destination_id, {})
    priority_index = {
        str(place["id"]): place.get("priority", 0)
        for place in profile_input.get("attraction_catalog", [])
    }
    highlight_ids = {
        str(item["id"]) for item in profile.get("highlights", [])
        if item.get("id") is not None
    }
    detail_cache = profile.get("tour_detail_cache", {})
    # Detail cache is normally supplied separately; profiles need not contain it.
    attraction_index = {}
    for raw in raw_places:
        cid = str(raw.get("contentid", ""))
        content_type = str(raw.get("contenttypeid", ""))
        if not cid or content_type not in TOUR_CATEGORY_MAP:
            continue
        name = _clean(raw.get("title"))
        if not name:
            continue
        if not classify_recommendation_target(raw)["recommendable"]:
            continue
        profile_priority = priority_index.get(cid, 0)
        is_highlight = cid in highlight_ids
        priority_score = 3 if is_highlight else (2 if profile_priority > 0 else 1)
        image_url = raw.get("firstimage") or raw.get("firstimage2") or ""
        longitude = normalize_coordinate(raw.get("mapx"))
        latitude = normalize_coordinate(raw.get("mapy"))
        attraction_index[cid] = {
            "id": cid, "contentid": cid, "name": name,
            "category": TOUR_CATEGORY_MAP[content_type],
            "contenttypeid": content_type,
            "address": _clean(raw.get("addr1")),
            "overview": _clean(detail_cache.get(cid, {}).get("overview")),
            "image_url": image_url,
            "has_image": bool(image_url),
            "has_overview": len(_clean(detail_cache.get(cid, {}).get("overview"))) >= 30,
            "latitude": latitude, "longitude": longitude,
            "has_coordinates": latitude is not None and longitude is not None,
            "homepage": detail_cache.get(cid, {}).get("homepage", ""),
            "tel": detail_cache.get(cid, {}).get("tel", ""),
            "priority_score": priority_score,
            "is_highlight": is_highlight,
            "is_profile_priority": profile_priority > 0,
            "price": None, "price_source": "미확보",
            "source": "한국관광공사 TourAPI",
        }
    return rank_attractions(list(attraction_index.values()))


def rank_attractions(catalog: list[dict]) -> list[dict]:
    results = []
    for place in catalog:
        item = dict(place)
        if item.get("is_highlight"):
            item["priority_label"] = "대표 추천"
        elif item.get("is_profile_priority"):
            item["priority_label"] = "추천 관광지"
        else:
            item["priority_label"] = "일반 관광지"
        item["moods"] = get_attraction_moods(item)
        results.append(item)
    return sorted(results, key=lambda x: (
        -x.get("priority_score", 0), -int(bool(x.get("has_image"))),
        -int(bool(x.get("has_overview"))), x.get("name", "")
    ))


def filter_attractions(catalog: list[dict], keyword: str | None = None,
                       category: str | None = None, priority: str | None = None,
                       mood: str | None = None, image_only: bool = False,
                       overview_only: bool = False) -> list[dict]:
    results = []
    for place in catalog:
        if keyword and keyword.casefold() not in place.get("name", "").casefold():
            continue
        if category and category != "전체" and place.get("category") != category:
            continue
        if priority and priority != "전체" and place.get("priority_label") != priority:
            continue
        if mood and mood != "전체" and mood not in place.get("moods", []):
            continue
        if image_only and not place.get("has_image"):
            continue
        if overview_only and not place.get("has_overview"):
            continue
        results.append(place)
    return sorted(results, key=lambda x: (
        -x.get("priority_score", 0), -int(bool(x.get("has_image"))),
        -int(bool(x.get("has_overview"))), x.get("name", "")
    ))
