"""Destination discovery using saved profile embeddings and reference cost data."""
from math import sqrt
from statistics import median
from .data_loader import load_json, load_destination_profiles, load_destination_embeddings, load_destination_registry
from .accommodation import build_accommodation_catalog
from .restaurants import is_valid_meal_menu
from .rag import embed_texts

def cosine(a, b):
    if len(a) != len(b):
        raise ValueError("Embedding dimensions differ")
    norm = sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/norm if norm else 0.0

def discover(data_dir, preference, budget, conditions, origin):
    profiles = load_destination_profiles(data_dir)
    embeddings = load_destination_embeddings(data_dir)
    query = embed_texts([preference], model=embeddings["model"])[0]
    facilities = load_json(data_dir / "city_transport_index.json")
    cache = load_json(data_dir / "transport_schedule_cache.json")
    rooms = load_json(data_dir / "regional_room_records.json")
    food = load_json(data_dir / "good_price_food.json")
    registry = {str(r["destination_id"]): r for r in load_destination_registry(data_dir)}
    people = conditions["travelers"]
    from datetime import date
    nights = (date.fromisoformat(conditions["return_date"])-date.fromisoformat(conditions["departure_date"])).days
    if nights < 1:
        raise ValueError("귀가일은 출발일보다 뒤여야 합니다.")
    def ids(city, service):
        return {str(x["id"]) for x in facilities.get(city, {}).get(service, [])}
    rows = []
    for record in embeddings["records"]:
        did = str(record["id"])
        if did not in registry or did not in profiles:
            continue
        reg, profile = registry[did], profiles[did]
        city = reg["city"]
        subregions = {(x["province"], x["city"]) for x in reg.get("subregions", [])}
        subregions.add((reg["province"], city))
        prices = [float(m["price"]) for f in food if (f.get("province"),f.get("city")) in subregions for m in f.get("menus",[]) if is_valid_meal_menu(m)]
        food_cost = round(median(prices)* (3*nights+1)*people) if prices else None
        stays = build_accommodation_catalog(did, rooms, conditions)
        stay_cost = int(median([x["price"] for x in stays])) if stays else None
        fares = [[], []]
        for key, entry in cache.items():
            parts = key.split("|")
            if len(parts)!=4:
                continue
            service, dep, arr, day = parts
            a,b = ids(origin,service),ids(city,service)
            direction = 0 if dep in a and arr in b else 1 if dep in b and arr in a else None
            if direction is None:
                continue
            for row in entry.get("rows", []):
                try:
                    fare = int(row.get("adultcharge") if service=="train" else row.get("charge"))
                    if fare > 0:
                        fares[direction].append(fare)
                except (ValueError,TypeError):
                    continue
        transport = (min(fares[0])+min(fares[1]))*people if all(fares) else None
        costs = [food_cost, stay_cost, transport]
        total = sum(costs) if all(x is not None for x in costs) else None
        rows.append(dict(id=did, city=city, profile=profile, similarity=cosine(query,record["embedding"]), food=food_cost, stay=stay_cost, transport=transport, total=total, known=sum(x for x in costs if x is not None)))
    return sorted(rows,key=lambda r:(0 if r["total"] is not None and r["total"]<=budget else 1 if r["total"] is None else 2,-r["similarity"]))
