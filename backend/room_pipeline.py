"""TourAPI room detail cache and regional room-price normalization (Colab Cells 139-142)."""
from __future__ import annotations
import json
import time
from pathlib import Path
from .data_pipeline import tour_fetch_all, save_json_atomic

def _positive_int(value):
    text=str(value or "").replace(",","").replace("원","").strip()
    if not text.isdigit(): return None
    number=int(text)
    return number if number>0 else None

def refresh_room_records(data_dir, registry, regional_tour_data, sample_size=20):
    root=Path(data_dir)
    cache_path=root/"tour_room_cache.json"
    try: cache=json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError): cache={}
    regional={}
    errors=[]
    for destination in registry:
        did=str(destination["destination_id"])
        hotels=[x for x in regional_tour_data.get(did,[]) if str(x.get("contenttypeid"))=="32"]
        cached=[x for x in hotels if str(x.get("contentid")) in cache]
        uncached=[x for x in hotels if str(x.get("contentid")) not in cache]
        # Preserve all previously cached facilities, then add deterministic new samples.
        selected=(cached+uncached)[:sample_size]
        records=[]
        for hotel in selected:
            cid=str(hotel.get("contentid"))
            try:
                if cid not in cache:
                    cache[cid]=tour_fetch_all("detailInfo2",contentId=cid,contentTypeId="32")
                    time.sleep(.2)
                for room in cache[cid]:
                    prices={
                        "offseason_weekday":_positive_int(room.get("roomoffseasonminfee1")),
                        "offseason_weekend":_positive_int(room.get("roomoffseasonminfee2")),
                        "peak_weekday":_positive_int(room.get("roompeakseasonminfee1")),
                        "peak_weekend":_positive_int(room.get("roompeakseasonminfee2")),
                    }
                    records.append({
                        "contentid":cid,
                        "accommodation_name":hotel.get("title",""),
                        "room_name":" ".join(str(room.get("roomtitle") or "").split()),
                        "base_count":_positive_int(room.get("roombasecount")),
                        "max_count":_positive_int(room.get("roommaxcount")),
                        "prices":prices,
                        "has_price":any(v is not None for v in prices.values()),
                        "source":"한국관광공사 TourAPI",
                        "is_live_booking_price":False,
                    })
            except Exception as exc:
                errors.append({"destination_id":did,"contentid":cid,"error":str(exc)})
            save_json_atomic(cache_path,cache)
        regional[did]=records
        save_json_atomic(root/"regional_room_records.json",regional)
    return regional,errors
