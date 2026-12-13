"""Admin-only data refresh pipeline ported from the final Colab notebook.

Run from the repository root:
  python -m scripts.refresh_travel_data --good-price-csv /path/to/CSV
API keys are read from environment variables; never commit credentials or generated secrets.
"""
from __future__ import annotations
import csv
import hashlib
import html
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from .config import get_secret
from .rag import embed_texts, CHAT_MODEL

TOUR_BASE = "https://apis.data.go.kr/B551011/KorService2"
TOUR_TYPES = {"12":"attraction","14":"culture","15":"festival","25":"course","28":"leisure","32":"accommodation","38":"shopping","39":"food"}
INITIAL_DESTINATIONS = [
    ("강원특별자치도","강릉시"),("강원특별자치도","속초시"),("강원특별자치도","춘천시"),
    ("전북특별자치도","전주시"),("경상북도","경주시"),("전남광주통합특별시","여수시"),
    ("전북특별자치도","군산시"),("경상남도","통영시"),
]
MOODS = {
 "바다":"해변, 해안 풍경, 바다 전망, 해안 산책로를 즐기는 여행",
 "자연·힐링":"산, 숲, 호수, 계곡, 수목원 등 자연 속에서 휴식하고 산책하는 여행",
 "역사·문화":"역사 유적, 전통 건축물, 박물관, 지역 문화와 문화유산을 경험하는 여행",
 "맛집 탐방":"지역 특산 음식, 전통시장, 지역 맛집과 카페를 즐기는 여행",
 "사진·감성":"아름다운 풍경, 감성적인 거리, 사진 촬영 명소와 예술 공간을 즐기는 여행",
 "체험·액티비티":"레포츠, 야외 활동, 체험 프로그램, 친구들과 즐기는 활동적인 여행",
 "도시 여행":"도심 거리, 쇼핑, 문화 공간, 전시와 도시의 활기를 즐기는 여행",
 "조용한 휴식":"복잡한 일상에서 벗어나 조용하고 여유로운 시간을 보내는 여행",
}
EXCLUDE_PATTERNS = [r"화장실$",r"주차장$",r"여객터미널$",r"버스터미널$",r"버스정류장$",r"관광안내센터$",r"관광안내소$"]
WHITELIST = {"BTS 버스정류장"}

def _key(name: str) -> str:
    value = get_secret(name)
    if not value:
        raise RuntimeError(f"필수 API Key가 설정되지 않았습니다: {name}")
    return str(value).strip()

def save_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")
    tmp.replace(path)

def _json(path: Path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError): return default

def tour_request(endpoint: str, **params):
    query={"serviceKey":_key("TOUR_API_KEY"),"MobileOS":"ETC","MobileApp":"DdeoNaja",
           "_type":"json","numOfRows":100,"pageNo":1,**params}
    response=requests.get(f"{TOUR_BASE}/{endpoint}",params=query,timeout=35)
    response.raise_for_status()
    try: root=response.json()["response"]
    except (ValueError,KeyError,TypeError) as exc: raise RuntimeError(f"TourAPI JSON 오류: {endpoint}") from exc
    header=root.get("header",{})
    if str(header.get("resultCode"))!="0000":
        raise RuntimeError(f"TourAPI {endpoint}: {header.get('resultMsg',header.get('resultCode'))}")
    body=root.get("body") or {}; items=body.get("items") or {}
    rows=items.get("item",[]) if isinstance(items,dict) else []
    if isinstance(rows,dict): rows=[rows]
    return rows,int(body.get("totalCount") or 0)

def tour_fetch_all(endpoint, **params):
    all_rows=[]; page=1; total=0
    while True:
        rows,total=tour_request(endpoint,numOfRows=100,pageNo=page,**params)
        all_rows.extend(rows)
        if not rows or len(all_rows)>=total: break
        page+=1; time.sleep(.2)
        if page>100: break
    return all_rows

def collect_national_region_codes():
    provinces=tour_fetch_all("ldongCode2",lDongListYn="N")
    result=[]
    for p in provinces:
        pc=str(p["code"]); pname=p["name"]
        if pname=="세종특별자치시":
            result.append({"province":pname,"city":pname,"legal_area_code":pc,"legal_sigungu_code":None})
            continue
        for city in tour_fetch_all("ldongCode2",lDongListYn="N",lDongRegnCd=pc):
            result.append({"province":pname,"city":city["name"],"legal_area_code":pc,"legal_sigungu_code":str(city["code"])})
        time.sleep(.2)
    return result

def build_registry(region_codes):
    idx={(x["province"],x["city"]):x for x in region_codes}
    children={}
    for row in region_codes:
        parent=row["city"].split(" ")[0]
        children.setdefault((row["province"],parent),[]).append(row)
    registry=[]
    for province,city in INITIAL_DESTINATIONS:
        row=idx.get((province,city))
        if not row:
            # Handle official spelling changes by normalized prefix only when unambiguous.
            matches=[v for (p,c),v in idx.items() if p==province and c.startswith(city)]
            row=matches[0] if len(matches)==1 else None
        if not row: continue
        item={"destination_id":f'{row["legal_area_code"]}_{row["legal_sigungu_code"]}',**row}
        item["subregions"]=[row]+[x for x in children.get((province,city),[]) if x["city"].startswith(city+" ")]
        registry.append(item)
    return registry

def _valid_region(row,region):
    addr=str(row.get("addr1") or "")
    area=str(row.get("lDongRegnCd") or ""); sig=str(row.get("lDongSignguCd") or "")
    if area and area!=str(region["legal_area_code"]): return False
    if sig and region.get("legal_sigungu_code") and sig!=str(region["legal_sigungu_code"]): return False
    if area and sig: return True
    return region["province"] in addr and region["city"] in addr

def collect_region_tour_data(region, existing=None, extra_keywords=None):
    rows=tour_fetch_all("areaBasedList2",lDongRegnCd=str(region["legal_area_code"]),
                        **({"lDongSignguCd":str(region["legal_sigungu_code"])} if region.get("legal_sigungu_code") else {}))
    validated=[x for x in rows if _valid_region(x,region)]
    additions=[]
    for word in dict.fromkeys(extra_keywords or []):
        found=tour_fetch_all("searchKeyword2",keyword=word)
        additions.extend(x for x in found if _valid_region(x,region))
        time.sleep(.2)
    index={}
    for row in validated+additions+(existing or []):
        cid=str(row.get("contentid") or "")
        if not cid: continue
        if cid not in index: index[cid]=dict(row)
        else:
            for k,v in row.items():
                if not index[cid].get(k) and v: index[cid][k]=v
    return list(index.values())

def clean_text(value):
    text=html.unescape(str(value or ""))
    text=re.sub(r"<br\\s*/?>"," ",text,flags=re.I)
    text=re.sub(r"<[^>]+>"," ",text)
    return re.sub(r"\\s+"," ",text).strip()

def collect_tour_detail(content_id):
    rows,_=tour_request("detailCommon2",contentId=str(content_id))
    if not rows: return {}
    row=rows[0]
    return {"contentid":str(content_id),"title":row.get("title",""),"overview":clean_text(row.get("overview")),
            "homepage":row.get("homepage",""),"tel":row.get("tel",""),"source":"한국관광공사 TourAPI"}

def normalize_place(row,region,detail):
    type_id=str(row.get("contenttypeid","")); name=clean_text(row.get("title"))
    overview=clean_text(detail.get("overview"))
    try: lon=float(row.get("mapx")); lat=float(row.get("mapy"))
    except (TypeError,ValueError): lon=lat=None
    coords=lon is not None and lat is not None and 124<=lon<=132 and 33<=lat<=39
    meaningful=len(overview)>=30 and overview!=name
    recommendable=name in WHITELIST or not any(re.search(p,name) for p in EXCLUDE_PATTERNS)
    return {"id":f"tour_{row['contentid']}","contentid":str(row["contentid"]),"name":name,
      "type":TOUR_TYPES.get(type_id,"unknown"),"content_type_id":type_id,
      "province":region["province"],"city":region["city"],"address":clean_text(row.get("addr1")),
      "latitude":lat if coords else None,"longitude":lon if coords else None,"has_coordinates":coords,
      "overview":overview,"has_meaningful_overview":meaningful,"overview_length":len(overview),
      "homepage":detail.get("homepage",""),"tel":detail.get("tel",""),
      "image_url":row.get("firstimage") or row.get("firstimage2") or "",
      "category":row.get("cat3") or row.get("cat2") or "",
      "source":"한국관광공사 TourAPI","recommendable":recommendable,
      "exclusion_reason":"" if recommendable else "편의·교통·안내시설",
      "embedding_eligible":recommendable and meaningful}

def _embedding_doc(place):
    return "\\n".join([place.get("name",""),place.get("type",""),place.get("category",""),
      place.get("address",""),place.get("overview","")]).strip()

def _generate_profile(client, evidence):
    prompt = """너는 20대 대학생을 위한 국내 여행 추천 서비스의 여행 지역 분석 전문가다.
제공된 TourAPI 데이터만 근거로 지역 특성을 분석한다. 입력에 없는 관광지를 만들지 말고 가격·혼잡도·운영시간·예약 가능 여부를 추정하지 않는다. 정보가 부족하면 limitations에 기록한다.
해당 지역에 적합한 여행 감성을 최대 4개 선정한다: 바다, 자연·힐링, 역사·문화, 맛집 탐방, 사진·감성, 체험·액티비티, 도시 여행, 조용한 휴식.
다음 JSON만 반환한다: {"destination_id":"입력 ID","city":"입력 도시","summary":"200~400자 요약","moods":["감성"],"highlights":[{"id":"입력 관광지 ID","name":"관광지명","reason":"근거"}],"recommended_activities":["활동"],"food_characteristics":"먹거리 특성","shopping_characteristics":"쇼핑 특성","limitations":["한계"]}.
highlights 최대 8개, recommended_activities 최대 5개. 관광지 ID는 반드시 attraction_catalog 안에서만 선택한다."""
    response=client.chat.completions.create(model=CHAT_MODEL,response_format={"type":"json_object"},messages=[{"role":"system","content":prompt},{"role":"user","content":json.dumps(evidence,ensure_ascii=False)}])
    profile=json.loads(response.choices[0].message.content or "{}")
    required=["destination_id","city","summary","moods","highlights","recommended_activities","food_characteristics","shopping_characteristics","limitations"]
    if any(k not in profile for k in required): raise RuntimeError("Destination Profile 필수 필드 누락")
    if str(profile["destination_id"])!=str(evidence["destination_id"]) or profile["city"]!=evidence["city"]: raise RuntimeError("Destination Profile 지역 정보 불일치")
    if not isinstance(profile["summary"],str) or not profile["summary"].strip(): raise RuntimeError("Destination Profile 요약 누락")
    valid_moods=set(MOODS); profile["moods"]=list(dict.fromkeys(x for x in profile["moods"] if x in valid_moods))[:4]
    attraction_index={str(x["id"]):x for x in evidence["attraction_catalog"]}; valid_details={str(x["id"]) for x in evidence["detailed_evidence"]}
    highlights=[]; seen=set()
    for item in profile["highlights"]:
        if not isinstance(item,dict): continue
        cid=str(item.get("id","")); reason=item.get("reason","")
        if cid not in attraction_index or cid in seen or not isinstance(reason,str) or not reason.strip(): continue
        original=attraction_index[cid]; highlights.append({"id":cid,"name":original["name"],"reason":reason,"evidence_level":"official_overview" if cid in valid_details else "basic_information"}); seen.add(cid)
    profile["highlights"]=highlights[:8]
    profile["recommended_activities"]=[x for x in profile["recommended_activities"] if isinstance(x,str) and x.strip()][:5]
    profile["limitations"]=[x for x in profile["limitations"] if isinstance(x,str) and x.strip()]
    if not profile["moods"] or not profile["highlights"]: raise RuntimeError("유효한 여행 감성 또는 대표 관광지 부족")
    profile["province"]=evidence["province"]; profile["source"]="한국관광공사 TourAPI"; profile["detail_count"]=len(evidence["detailed_evidence"])
    return profile

def _process_good_price_csv(csv_path, data_dir):
    import pandas as pd
    df=None; last=None
    for enc in ("utf-8-sig","cp949","euc-kr"):
        try: df=pd.read_csv(csv_path,encoding=enc); break
        except UnicodeDecodeError as exc: last=exc
    if df is None: raise ValueError("착한가격업소 CSV 인코딩을 확인할 수 없습니다.") from last
    food_categories={"한식","중식","일식","양식","기타요식업","베이커리"}
    def convert(frame,is_stay):
        output=[]
        for idx,row in frame.iterrows():
            menus=[]
            for n in range(1,5):
                name=row.get(f"메뉴{n}"); price=row.get(f"가격{n}")
                if pd.isna(name) or pd.isna(price): continue
                name=str(name).strip()
                if not name: continue
                try: price=float(price)
                except (ValueError,TypeError): continue
                menus.append({"name":name,"price":price,"price_valid":price>=100,
                              "is_day_use":is_stay and "대실" in name,"price_source":"registered"})
            output.append({"id":f"goodprice_{idx}","name":str(row.get("업소명","")).strip(),
              "province":str(row.get("시도","")).strip(),"city":str(row.get("시군","")).strip(),
              "category":str(row.get("업종","")).strip(),"address":str(row.get("주소","")).strip(),
              "type":"accommodation" if is_stay else "food","menus":menus,
              "latitude":None,"longitude":None,"source":"행정안전부 착한가격업소",
              "data_date":"2026-09-30"})
        return output
    food=convert(df[df["업종"].isin(food_categories)].copy(),False)
    stay=convert(df[df["업종"]=="숙박업"].copy(),True)
    save_json_atomic(data_dir/"good_price_food.json",food)
    save_json_atomic(data_dir/"good_price_stay.json",stay)
    return {"food":len(food),"stay":len(stay)}

def _profile_detail_sample_ids(rows, limit=40):
    from collections import defaultdict, deque
    low=[r'체육관',r'체육센터',r'축구장',r'축구공원',r'볼링장',r'스쿼시장',r'빙상장',r'헬스장',r'사우나',r'골프연습장']
    groups=defaultdict(list)
    for row in rows:
        if str(row.get('contenttypeid')) not in {'12','14','28'}: continue
        name=clean_text(row.get('title'))
        if name not in WHITELIST and any(re.search(p,name) for p in EXCLUDE_PATTERNS): continue
        priority=0 if any(re.search(p,name) for p in low) else 1
        category=row.get('lclsSystm3') or row.get('lclsSystm2') or row.get('lclsSystm1') or row.get('cat3') or row.get('cat2') or row.get('cat1') or str(row.get('contenttypeid'))
        groups[str(category)].append((priority,str(row.get('contentid'))))
    queues={k:deque(sorted(v,key=lambda x:-x[0])) for k,v in groups.items()}
    selected=[]
    for priority in (1,0):
        while len(selected)<limit:
            added=False
            for key in list(queues):
                if queues[key] and queues[key][0][0]==priority:
                    selected.append(queues[key].popleft()[1]); added=True
                if not queues[key]: del queues[key]
                if len(selected)>=limit: break
            if not added: break
    return set(selected)
def refresh_data_pipeline(data_dir: str|Path, good_price_csv: str|Path,
                          refresh_regions: bool=True, refresh_details: bool=True,
                          build_vectors: bool=True, collect_profiles: bool=True,
                          collect_tago_index: bool=True,
                          transport_departure_date: str|None=None,
                          transport_return_date: str|None=None,
                          transport_origin_city: str="서울"):
    """Run the Colab static-data pipeline. This is an admin operation, not a web request."""
    from openai import OpenAI
    import chromadb
    data_dir=Path(data_dir); data_dir.mkdir(parents=True,exist_ok=True)
    report={"started_at":datetime.now(timezone.utc).isoformat(),"regions":[],"errors":[]}
    report["good_price"]=_process_good_price_csv(Path(good_price_csv),data_dir)
    if collect_tago_index:
        try:
            from .tago_index import collect_city_transport_index
            transport_index, transport_errors = collect_city_transport_index()
            save_json_atomic(data_dir/"city_transport_index.json", transport_index)
            report["transport_index"] = {city:{kind:len(items) for kind,items in services.items()} for city,services in transport_index.items()}
            report["transport_index_errors"] = transport_errors
        except Exception as exc:
            report["errors"].append({"stage":"TAGO facility index","error":str(exc)})
            transport_index = _json(data_dir/"city_transport_index.json", {})
            if not transport_index:
                raise
    else:
        transport_index = _json(data_dir/"city_transport_index.json", {})

    region_codes=collect_national_region_codes()
    save_json_atomic(data_dir/"national_region_codes.json",region_codes)
    registry=build_registry(region_codes)
    save_json_atomic(data_dir/"destination_registry.json",registry)
    region_dir=data_dir/"regions"; region_dir.mkdir(exist_ok=True)
    detail_cache=_json(data_dir/"tour_detail_cache.json",{})
    all_places=[]; evidence_inputs=[]; regional_raw={}

    for destination in registry:
        did=destination["destination_id"]; path=region_dir/f"{did}_tour_data.json"
        try:
            old=_json(path,[]) if path.exists() else []
            rows=collect_destination_rows(destination, old, refresh_regions)
            save_json_atomic(path,rows)
            regional_raw[did]=rows
            profile_detail_ids=_profile_detail_sample_ids(rows,limit=40)
            normalized=[]
            for row in rows:
                type_id=str(row.get("contenttypeid",""))
                if type_id not in {"12","14","28","32","38","39","15","25"}: continue
                cid=str(row.get("contentid"))
                detail=detail_cache.get(cid,{})
                if refresh_details and type_id in {"12","14","28"} and cid in profile_detail_ids and cid not in detail_cache:
                    try: detail=collect_tour_detail(cid); detail_cache[cid]=detail
                    except Exception as exc: report["errors"].append({"city":destination["city"],"contentid":cid,"stage":"detail","error":str(exc)})
                    time.sleep(.2)
                normalized.append(normalize_place(row,destination,detail))
            save_json_atomic(data_dir/"tour_detail_cache.json",detail_cache)
            save_json_atomic(data_dir/f"{did}_places.json",normalized)
            all_places.extend(normalized)
            evidence_inputs.append(build_city_evidence(destination,normalized))
            report["regions"].append({"destination_id":did,"city":destination["city"],"raw":len(rows),"normalized":len(normalized)})
        except Exception as exc:
            report["errors"].append({"city":destination["city"],"stage":"tour_collection","error":str(exc)})
            if not path.exists(): raise

    try:
        from .room_pipeline import refresh_room_records
        room_records, room_errors = refresh_room_records(data_dir, registry, regional_raw, sample_size=20)
        report["room_records"] = {did:len(rows) for did,rows in room_records.items()}
        report["room_errors"] = room_errors
    except Exception as exc:
        report["errors"].append({"stage":"TourAPI room details","error":str(exc)})
        if not (data_dir/"regional_room_records.json").exists():
            raise

    if transport_departure_date and transport_return_date:
        from .tago_collection import build_schedule_tasks, collect_schedules
        transport_index = transport_index or _json(data_dir/"city_transport_index.json", {})
        trip_dates = {"departure_date": transport_departure_date, "return_date": transport_return_date}
        tasks = build_schedule_tasks(transport_index, transport_origin_city, trip_dates)
        cache = _json(data_dir/"transport_schedule_cache.json", {})
        route_index = _json(data_dir/"transport_route_index.json", {})
        results, errors, stats = collect_schedules(tasks, cache, route_index, data_dir/"transport_schedule_cache.json", data_dir/"transport_route_index.json")
        report["tago_schedule_collection"] = stats
        report["tago_schedule_errors"] = errors[:100]
        report["tago_schedule_coverage"] = {
            city: {
                "outbound_routes": sum(1 for x in results if x["destination_city"]==city and x["direction"]=="outbound" and x["rows"]),
                "inbound_routes": sum(1 for x in results if x["destination_city"]==city and x["direction"]=="inbound" and x["rows"]),
                "outbound_schedules": sum(len(x["rows"]) for x in results if x["destination_city"]==city and x["direction"]=="outbound"),
                "inbound_schedules": sum(len(x["rows"]) for x in results if x["destination_city"]==city and x["direction"]=="inbound"),
            } for city in transport_index if city != transport_origin_city
        }
    # Destination Profile and input evidence, retaining old profile cache on failure.
    old_profiles=_json(data_dir/"destination_profiles.json",{})
    profile_inputs={x["destination_id"]:x for x in evidence_inputs}
    save_json_atomic(data_dir/"destination_profile_inputs.json",profile_inputs)
    profiles=dict(old_profiles) if not collect_profiles else {}
    if collect_profiles:
        client=OpenAI(api_key=_key("OPENAI_API_KEY"),timeout=60,max_retries=2)
        for evidence in evidence_inputs:
            did=evidence["destination_id"]; signature=hashlib.sha256(json.dumps(evidence,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            cached=old_profiles.get(did,{})
            if cached.get("signature")==signature:
                profiles[did]=cached; continue
            try: profiles[did]={"signature":signature,"profile":_generate_profile(client,evidence)}
            except Exception as exc:
                report["errors"].append({"city":evidence["city"],"stage":"profile","error":str(exc)})
                if did in old_profiles: profiles[did]=old_profiles[did]
        save_json_atomic(data_dir/"destination_profiles.json",profiles)

    # Keep attraction vectors separate from destination-profile vectors.
    if build_vectors:
        model=os.getenv("DDEONAJA_EMBEDDING_MODEL","text-embedding-3-large")
        old_places=_json(data_dir/"tour_place_embeddings.json",{})
        reusable={x["id"]:x for x in old_places.get("records",[])} if old_places.get("model")==model else {}
        places=[p for p in all_places if p["embedding_eligible"]]
        pending=[]; records=[]
        for p in places:
            doc=_embedding_doc(p); previous=reusable.get(p["id"])
            if previous and previous.get("document")==doc and len(previous.get("embedding",[]))==3072:
                records.append({**previous,"metadata":{"name":p["name"],"province":p["province"],"city":p["city"],"type":p["type"],"source":p["source"]}})
            else: pending.append((p,doc))
        client=OpenAI(api_key=_key("OPENAI_API_KEY"),timeout=60,max_retries=2)
        for offset in range(0,len(pending),20):
            batch=pending[offset:offset+20]
            response=client.embeddings.create(model=model,input=[x[1] for x in batch])
            for (place,doc),item in zip(batch,response.data):
                records.append({"id":place["id"],"document":doc,"metadata":{"name":place["name"],"province":place["province"],"city":place["city"],"type":place["type"],"source":place["source"]},"embedding":item.embedding})
        ids=[x["id"] for x in records]
        if len(ids)!=len(set(ids)): raise RuntimeError("중복 관광지 ID가 임베딩 결과에 있습니다.")
        save_json_atomic(data_dir/"tour_place_embeddings.json",{"model":model,"dimensions":3072,"records":records})
        chroma=chromadb.PersistentClient(path=str(data_dir/"chroma_db"))
        collection=chroma.get_or_create_collection("domestic_tour_places",metadata={"hnsw:space":"cosine"})
        existing=set(collection.get(include=[]).get("ids",[]))
        for offset in range(0,len(records),100):
            batch=records[offset:offset+100]
            collection.upsert(ids=[x["id"] for x in batch],documents=[x["document"] for x in batch],embeddings=[x["embedding"] for x in batch],metadatas=[x["metadata"] for x in batch])
        obsolete=existing-set(ids)
        if obsolete: collection.delete(ids=list(obsolete))
        # City-profile embeddings drive destination discovery; never overwrite them with attraction vectors.
        old_city=_json(data_dir/"destination_embeddings.json",{})
        old_city_index={x["id"]:x for x in old_city.get("records",[])} if old_city.get("model")==model else {}
        profile_records=[]; profile_pending=[]
        for did,wrapped in profiles.items():
            profile=wrapped.get("profile",wrapped)
            highlight_names=" ".join(x.get("name","") for x in profile.get("highlights",[]) if isinstance(x,dict))
            doc=" ".join([profile.get("city",""),profile.get("summary","")," ".join(profile.get("moods",[])),highlight_names," ".join(profile.get("recommended_activities",[])),profile.get("food_characteristics",""),profile.get("shopping_characteristics","")]).strip()
            if not doc: continue
            prev=old_city_index.get(str(did))
            if prev and prev.get("document")==doc and len(prev.get("embedding",[]))==3072:
                profile_records.append(prev)
            else: profile_pending.append((str(did),doc,profile))
        for offset in range(0,len(profile_pending),20):
            batch=profile_pending[offset:offset+20]
            response=client.embeddings.create(model=model,input=[x[1] for x in batch])
            for (did,doc,profile),item in zip(batch,response.data):
                city=next((x["city"] for x in registry if str(x["destination_id"])==did),profile.get("city",""))
                profile_records.append({"id":did,"city":city,"document":doc,"embedding":item.embedding})
        save_json_atomic(data_dir/"destination_embeddings.json",{"model":model,"dimensions":3072,"records":profile_records})
        report["embeddings"]={"place_reused":len(records)-len(pending),"place_created":len(pending),"place_total":len(records),"destination_profiles":len(profile_records),"chroma_count":collection.count()}
    report["finished_at"]=datetime.now(timezone.utc).isoformat()
    save_json_atomic(data_dir/"pipeline_report.json",report)
    return report

def collect_destination_rows(destination, existing, refresh):
    if existing and not refresh: return existing
    merged={}
    for region in destination.get("subregions",[]) or [destination]:
        rows=collect_region_tour_data(region,existing=existing if region==destination else None)
        for row in rows:
            cid=str(row.get("contentid") or "")
            if cid not in merged: merged[cid]=dict(row)
            else:
                for k,v in row.items():
                    if not merged[cid].get(k) and v: merged[cid][k]=v
    return list(merged.values())

def build_city_evidence(destination, places):
    """Build the same Destination Profile input contract as Colab Cells 112-122."""
    from collections import Counter, defaultdict, deque
    types=Counter(p["type"] for p in places)
    attractions=[p for p in places if p["type"] in {"attraction","culture","leisure"} and p["recommendable"]]
    food=[p for p in places if p["type"]=="food"]
    shopping=[p for p in places if p["type"]=="shopping"]
    low_patterns=[r"체육관",r"체육센터",r"축구장",r"축구공원",r"볼링장",r"스쿼시장",r"빙상장",r"헬스장",r"사우나",r"골프연습장"]
    groups=defaultdict(list)
    for p in attractions:
        priority=0 if any(re.search(pattern,p["name"]) for pattern in low_patterns) else 1
        p["profile_priority"]=priority
        category=p.get("category") or p.get("type")
        p["integrated_category"]=category
        groups[category].append(p)
    for group in groups.values(): group.sort(key=lambda x:(-x["profile_priority"],x["name"]))
    queues={k:deque(v) for k,v in groups.items()}; samples=[]
    while len(samples)<40 and queues:
        for key in list(queues):
            if queues[key]: samples.append(queues[key].popleft())
            if not queues[key]: del queues[key]
            if len(samples)>=40: break
    attraction_catalog=[{"id":p["contentid"],"name":p["name"],"type":p["type"],"category":p["integrated_category"],"priority":p["profile_priority"]} for p in attractions]
    food_catalog=[{"id":p["contentid"],"name":p["name"],"category":p["category"]} for p in food]
    shopping_catalog=[{"id":p["contentid"],"name":p["name"],"category":p["category"]} for p in shopping]
    details=[{"id":p["contentid"],"name":p["name"],"type":p["type"],"category":p["integrated_category"],"overview":p["overview"]} for p in samples if p["has_meaningful_overview"]]
    return {"destination_id":destination["destination_id"],"province":destination["province"],"city":destination["city"],"type_counts":dict(types),"attraction_catalog":attraction_catalog,"food_catalog":food_catalog,"shopping_catalog":shopping_catalog,"detail_sample_ids":[p["contentid"] for p in samples],"detailed_evidence":details}
