"""TAGO route discovery, schedule caching, parallel collection and round-trip estimation.
Ported from final Colab notebook Cells 154-168 and 159-165.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time as clock_time
from zoneinfo import ZoneInfo
from itertools import product
from pathlib import Path
from threading import Lock
import json
import math
import re
import time
from urllib.parse import unquote

from .config import get_secret
from .tago_index import SERVICES
from .data_pipeline import save_json_atomic

ENDPOINTS = {
    "train": ("GetStrtpntAlocFndTrainInfo", "depPlaceId", "arrPlaceId"),
    "express_bus": ("GetStrtpntAlocFndExpbusInfo", "depTerminalId", "arrTerminalId"),
    "intercity_bus": ("GetStrtpntAlocFndSuberbsBusInfo", "depTerminalId", "arrTerminalId"),
}
BOOKING_URLS = {
    "train": "https://www.korail.com/",
    "express_bus": "https://www.kobus.co.kr/",
    "intercity_bus": "https://txbus.t-money.co.kr/",
}
CACHE_POLICY = {"positive_cache_ttl":21600,"empty_cache_ttl":1800,"max_workers":3,"request_interval":0.2}
TIME_POLICY = {"earliest_departure":"06:00","latest_destination_arrival":"14:00","earliest_return_departure":"16:00","latest_home_arrival":"23:59","minimum_stay_hours":4,"allow_reference":False}
_CACHE_LOCK=Lock()
_RATE_LOCK=Lock()
_LAST_REQUEST=0.0

def _request(service,endpoint,**params):
    api_service,key_name=SERVICES[service]
    key=get_secret(key_name)
    if not key: raise RuntimeError("TAGO API Key가 없습니다: "+key_name)
    from .tago_index import BASE
    response=__import__("requests").get(
        f"{BASE}/{api_service}/{endpoint}",
        params={"serviceKey":unquote(str(key).strip()),"_type":"json","numOfRows":100,"pageNo":1,**params},
        timeout=30)
    response.raise_for_status()
    root=response.json().get("response",{}); header=root.get("header",{})
    if str(header.get("resultCode")) not in {"0","00","0000"}:
        raise RuntimeError(f"TAGO {service}/{endpoint}: {header.get('resultMsg',header.get('resultCode'))}")
    body=root.get("body") or {}; items=body.get("items") or {}
    rows=items.get("item",[]) if isinstance(items,dict) else []
    if isinstance(rows,dict): rows=[rows]
    return rows or [],int(body.get("totalCount") or 0)

def _rate_limited_request(service,endpoint,**params):
    global _LAST_REQUEST
    with _RATE_LOCK:
        wait=CACHE_POLICY["request_interval"]-(time.monotonic()-_LAST_REQUEST)
        if wait>0: time.sleep(wait)
        _LAST_REQUEST=time.monotonic()
    return _request(service,endpoint,**params)

def _fetch_all(service,endpoint,**params):
    rows=[]; page=1
    while page<=100:
        batch,total=_rate_limited_request(service,endpoint,pageNo=page,numOfRows=100,**params)
        rows.extend(batch)
        if len(rows)>=total: break
        if not batch: raise RuntimeError("TAGO 페이지 조회 중 데이터 누락")
        page+=1
    if page>100: raise RuntimeError("TAGO 페이지 조회 한도 초과")
    return rows

def _cache_key(service,dep,arr,day):
    return "|".join((service,str(dep),str(arr),str(day)))

def _route_key(service,dep,arr):
    return "|".join((service,str(dep),str(arr)))

def _valid_cached(cache,key,now=None):
    item=cache.get(key)
    if not item: return None
    age=(now or time.time())-float(item.get("fetched_at",0))
    ttl=CACHE_POLICY["positive_cache_ttl"] if item.get("rows") else CACHE_POLICY["empty_cache_ttl"]
    return item.get("rows") if 0<=age<ttl else None

def fetch_schedule(service,dep_id,arr_id,travel_date,cache):
    key=_cache_key(service,dep_id,arr_id,travel_date)
    with _CACHE_LOCK:
        cached=_valid_cached(cache,key)
    if cached is not None: return {"rows":cached,"cache_hit":True,"api_calls":0}
    endpoint,dep_param,arr_param=ENDPOINTS[service]
    rows=[]; page=1; calls=0
    while page<=100:
        batch,total=_rate_limited_request(service,endpoint,**{dep_param:str(dep_id),arr_param:str(arr_id),"depPlandTime":travel_date,"pageNo":page,"numOfRows":100})
        calls+=1; rows.extend(batch)
        if len(rows)>=total: break
        if not batch: raise RuntimeError("운행정보 페이지 조회 중 데이터 누락")
        page+=1
    if page>100: raise RuntimeError("운행정보 페이지 조회 한도 초과")
    with _CACHE_LOCK: cache[key]={"rows":rows,"fetched_at":time.time()}
    return {"rows":rows,"cache_hit":False,"api_calls":calls}

def build_search_pairs(city_index,origin,destination):
    if origin not in city_index or destination not in city_index: raise KeyError("교통시설 인덱스에 없는 도시입니다.")
    pairs=[]
    for service in ENDPOINTS:
        for dep,arr in product(city_index[origin].get(service,[]),city_index[destination].get(service,[])):
            if str(dep["id"])==str(arr["id"]): continue
            if re.search(r"수수료",dep["name"]+" "+arr["name"]): continue
            pairs.append({"service":service,"departure_id":str(dep["id"]),"departure_name":dep["name"],"arrival_id":str(arr["id"]),"arrival_name":arr["name"]})
    unique={}
    for p in pairs: unique[(p["service"],p["departure_id"],p["arrival_id"])]=p
    return list(unique.values())

def build_schedule_tasks(city_index,origin,trip_dates):
    tasks=[]
    for destination in city_index:
        if destination==origin: continue
        pairs=build_search_pairs(city_index,origin,destination)
        for pair in pairs:
            tasks.append({**pair,"destination_city":destination,"direction":"outbound","travel_date":trip_dates["departure_date"].replace("-","")})
            tasks.append({"service":pair["service"],"departure_id":pair["arrival_id"],"departure_name":pair["arrival_name"],"arrival_id":pair["departure_id"],"arrival_name":pair["departure_name"],"destination_city":destination,"direction":"inbound","travel_date":trip_dates["return_date"].replace("-","")})
    return tasks

def collect_schedules(tasks,cache,route_index,cache_path=None,route_path=None):
    unique={}
    for task in tasks:
        key=_cache_key(task["service"],task["departure_id"],task["arrival_id"],task["travel_date"])
        unique.setdefault(key,[]).append(task)
    results=[]; errors=[]; hits=api_calls=0; started=time.perf_counter()
    def execute(group):
        task=group[0]
        return fetch_schedule(task["service"],task["departure_id"],task["arrival_id"],task["travel_date"],cache)
    with ThreadPoolExecutor(max_workers=CACHE_POLICY["max_workers"]) as pool:
        futures={pool.submit(execute,group):group for group in unique.values()}
        for index,future in enumerate(as_completed(futures),1):
            group=futures[future]; task=group[0]
            try:
                result=future.result(); hits+=int(result["cache_hit"]); api_calls+=result["api_calls"]
                for item in group: results.append({**item,"rows":result["rows"],"cache_hit":result["cache_hit"]})
                rk=_route_key(task["service"],task["departure_id"],task["arrival_id"])
                record=route_index.setdefault(rk,{"service":task["service"],"departure_id":task["departure_id"],"arrival_id":task["arrival_id"],"departure_name":task["departure_name"],"arrival_name":task["arrival_name"],"successful_dates":[],"empty_dates":[]})
                bucket="successful_dates" if result["rows"] else "empty_dates"
                other="empty_dates" if result["rows"] else "successful_dates"
                if task["travel_date"] not in record[bucket]: record[bucket].append(task["travel_date"])
                if task["travel_date"] in record[other]: record[other].remove(task["travel_date"])
                record["last_checked"]=time.time()
            except Exception as exc:
                for item in group: errors.append({**item,"error_type":type(exc).__name__,"error":str(exc)})
            if index%20==0:
                if cache_path: save_json_atomic(Path(cache_path),cache)
                if route_path: save_json_atomic(Path(route_path),route_index)
    if cache_path: save_json_atomic(Path(cache_path),cache)
    if route_path: save_json_atomic(Path(route_path),route_index)
    stats={"total_tasks":len(tasks),"unique_requests":len(unique),"duplicate_requests_merged":len(tasks)-len(unique),"cache_hits":hits,"api_calls":api_calls,"completed_tasks":len(results),"failed_tasks":len(errors),"nonempty_tasks":sum(bool(x["rows"]) for x in results),"elapsed_seconds":round(time.perf_counter()-started,2)}
    return results,errors,stats

def normalize_schedule(row,service,travel_date,is_reference=False):
    from .transport import _parse_tago_datetime
    if service=="train":
        dep=_parse_tago_datetime(row.get("depplandtime")); arr=_parse_tago_datetime(row.get("arrplandtime")); price=row.get("adultcharge"); grade=row.get("traingradename"); rid=row.get("trainno"); departure=row.get("depplacename"); arrival=row.get("arrplacename")
    else:
        dep=_parse_tago_datetime(row.get("depPlandTime")); arr=_parse_tago_datetime(row.get("arrPlandTime")); price=row.get("charge"); grade=row.get("gradeNm"); rid=row.get("routeId") or row.get("routeNm"); departure=row.get("depPlaceNm"); arrival=row.get("arrPlaceNm")
    try: price=int(price)
    except (TypeError,ValueError): return None
    if dep is None or arr is None or price<=0 or arr<=dep: return None
    duration=math.ceil((arr-dep).total_seconds()/60)
    actual_date=dep.strftime("%Y%m%d")
    return {"id":f"{service}_{rid}_{dep:%Y%m%d%H%M%S}","type":service,"grade":grade or service,"departure":departure or "","arrival":arrival or "","departure_time":dep.isoformat(),"arrival_time":arr.isoformat(),"duration_min":duration,"price":price,"travel_date":travel_date,"schedule_date":actual_date,"is_reference":bool(is_reference or actual_date!=travel_date),"price_source":"TAGO 실제 조회" if not is_reference else "TAGO 참고 날짜 조회","booking_url":BOOKING_URLS[service]}

def filter_options(options,conditions,direction,now=None):
    expected=date.fromisoformat(conditions["departure_date"] if direction=="outbound" else conditions["return_date"])
    policy={**TIME_POLICY,**conditions.get("transport_policy",{})}
    earliest=clock_time.fromisoformat(policy["earliest_departure" if direction=="outbound" else "earliest_return_departure"])
    latest=clock_time.fromisoformat(policy["latest_destination_arrival" if direction=="outbound" else "latest_home_arrival"])
    current=now or datetime.now(ZoneInfo('Asia/Seoul')).replace(tzinfo=None)
    results=[]; seen=set()
    for option in options:
        if option.get("is_reference") or not option.get("usable_for_booking",True): continue
        try: dep=datetime.fromisoformat(option["departure_time"]); arr=datetime.fromisoformat(option["arrival_time"])
        except (KeyError,ValueError,TypeError): continue
        if dep.date()!=expected or arr.date()!=expected or dep<=current or dep.time()<earliest or arr.time()>latest: continue
        key=(option["type"],option["id"],option["departure_time"],option["arrival_time"],option["price"])
        if key in seen: continue
        seen.add(key); results.append(option)
    return sorted(results,key=lambda x:(x["price"],x["duration_min"],x["departure_time"]))

def find_cheapest_round_trip(outbound,inbound,travelers,minimum_stay_hours=4):
    candidates=[]
    for go in outbound:
        for back in inbound:
            try:
                g_arr=datetime.fromisoformat(go["arrival_time"]); b_dep=datetime.fromisoformat(back["departure_time"])
            except (KeyError,ValueError,TypeError): continue
            stay=(b_dep-g_arr).total_seconds()/3600
            if stay<minimum_stay_hours: continue
            per_person=int(go["price"])+int(back["price"])
            candidates.append({"outbound":go,"inbound":back,"stay_hours":round(stay,2),"round_trip_price_per_person":per_person,"total_price":per_person*travelers})
    return min(candidates,key=lambda x:(x["total_price"],x["outbound"]["duration_min"]+x["inbound"]["duration_min"])) if candidates else None

def search_with_reference(city_index,origin,destination,conditions,cache,allow_reference=True,max_route_pairs=18):
    """Search exact travel dates; when unavailable, separately fetch today's reference fares."""
    result={"outbound":[],"inbound":[],"reference":{"outbound":[],"inbound":[]},"errors":[],"stats":{}}
    today=date.today().strftime("%Y%m%d")
    api_calls=0
    cache_hits=0
    for direction in ("outbound","inbound"):
        go=direction=="outbound"
        dep_city,arr_city=(origin,destination) if go else (destination,origin)
        day=conditions["departure_date"] if go else conditions["return_date"]
        travel_date=day.replace("-","")
        for pair in build_search_pairs(city_index,dep_city,arr_city)[:max_route_pairs]:
            try:
                actual=fetch_schedule(pair["service"],pair["departure_id"],pair["arrival_id"],travel_date,cache)
                api_calls += actual["api_calls"]
                cache_hits += int(actual["cache_hit"])
                options=[normalize_schedule(row,pair["service"],travel_date) for row in actual["rows"]]
                for option in options:
                    if option:
                        option["departure_id"]=pair["departure_id"]
                        option["arrival_id"]=pair["arrival_id"]
                        option["direction"]=direction
                        result[direction].append(option)
                if not actual["rows"] and allow_reference and travel_date>today:
                    ref=fetch_schedule(pair["service"],pair["departure_id"],pair["arrival_id"],today,cache)
                    api_calls += ref["api_calls"]
                    cache_hits += int(ref["cache_hit"])
                    for row in ref["rows"]:
                        option=normalize_schedule(row,pair["service"],travel_date,is_reference=True)
                        if option:
                            option["reference_date"]=today
                            option["departure_id"]=pair["departure_id"]
                            option["arrival_id"]=pair["arrival_id"]
                            option["direction"]=direction
                            result["reference"][direction].append(option)
            except Exception as exc:
                result["errors"].append({"direction":direction,"service":pair["service"],"departure":pair["departure_name"],"arrival":pair["arrival_name"],"error":str(exc)})
    for direction in ("outbound","inbound"):
        result[direction]=filter_options(result[direction],conditions,direction)
        result["reference"][direction]=sorted(result["reference"][direction],key=lambda x:(x["price"],x["duration_min"]))
    result["stats"]={"outbound":len(result["outbound"]),"inbound":len(result["inbound"]),"reference_outbound":len(result["reference"]["outbound"]),"reference_inbound":len(result["reference"]["inbound"]),"api_calls":api_calls,"cache_hits":cache_hits}
    return result
