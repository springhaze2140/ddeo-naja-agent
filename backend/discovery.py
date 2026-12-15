"""Full destination discovery pipeline based on Colab Cells 127-175."""
from __future__ import annotations
from datetime import date, datetime, timedelta
from itertools import combinations
from math import sqrt, ceil
from statistics import median
import re
from .data_loader import load_json, load_destination_profiles, load_destination_embeddings, load_destination_registry
from .rag import embed_texts

COST_POLICY={"fallback_meal_price":10000,"fallback_room_price":60000,"people_per_room":2,"activity_per_person_day":10000,"local_transport_per_person_day":6000,"reserve_rate":0.05,"min_food_businesses":5,"min_stay_businesses":3}
NON_MEAL=[r"아메리카노",r"카페라떼",r"커피",r"음료",r"주스",r"스무디",r"마들렌",r"스콘",r"쿠키",r"공기밥",r"사리",r"소주",r"맥주",r"막걸리",r"추가",r"세트",r"[2-9]\s*인",r"\d+\s*kg"]
FOOD_CATEGORIES={"한식","중식","일식","양식","기타요식업"}
ALIASES={"강원도":"강원특별자치도","전라북도":"전북특별자치도","전북":"전북특별자치도","전라남도":"전남광주통합특별시"}

def cosine_similarity(a,b):
    if len(a)!=len(b): raise ValueError("Embedding dimensions differ")
    d=sqrt(sum(float(x)**2 for x in a)*sum(float(y)**2 for y in b))
    return sum(float(x)*float(y) for x,y in zip(a,b))/d if d else 0.0

def normalize_trip_request(req):
    x=dict(req); s=date.fromisoformat(x["departure_date"]); e=date.fromisoformat(x["return_date"])
    if e<s: raise ValueError("귀가일은 출발일보다 빠를 수 없습니다.")
    if int(x["travelers"])<1 or int(x["total_budget"])<=0: raise ValueError("여행 인원과 예산을 확인해 주세요.")
    x["days"]=(e-s).days+1; x["nights"]=(e-s).days
    x["departure_date_tago"]=s.strftime("%Y%m%d"); x["return_date_tago"]=e.strftime("%Y%m%d")
    x["budget_per_person"]=int(x["total_budget"])/int(x["travelers"])
    x["departure_city"]=x.get("departure_city","서울")
    x["travel_preference"]="여행 감성: "+", ".join(x.get("selected_moods",[]))+"\n추가 선호: "+str(x.get("custom_preference",""))
    return x

def configure_meal_count(c,meal_count=None):
    x=dict(c)
    if meal_count is None: meal_count=2 if x["days"]==1 else x["days"]*3-2
    if type(meal_count) is not int or meal_count<0: raise ValueError("식사 횟수는 0 이상의 정수여야 합니다.")
    x["meal_count"]=meal_count
    return x

def _matches(b,d):
    p=ALIASES.get(str(b.get("province","")),b.get("province","")); target=ALIASES.get(d["province"],d["province"])
    city=str(b.get("city",""))
    return p==target and (city==d["city"] or city.startswith(d["city"]+" "))

def _food_cost(d,records,c,policy):
    per_restaurant=[]
    for b in records:
        if not _matches(b,d) or b.get("category") not in FOOD_CATEGORIES: continue
        prices=[]
        for m in b.get("menus",[]):
            try: p=float(m["price"])
            except (TypeError,ValueError,KeyError): continue
            n=str(m.get("name",""))
            if m.get("price_valid") and 4000<=p<=25000 and not any(re.search(q,n,re.I) for q in NON_MEAL): prices.append(p)
        if prices: per_restaurant.append(median(prices))
    if len(per_restaurant)>=policy["min_food_businesses"]: unit=int(median(per_restaurant)); source="착한가격업소 등록 메뉴 기반 추정"
    else: unit=policy["fallback_meal_price"]; source="기본 예산 계획값 (가격 표본 부족)"
    return {"meal_price":unit,"meal_count":c["meal_count"],"total_food_cost":unit*c["meal_count"]*c["travelers"],"sample_count":len(per_restaurant),"source":source}

def _stay_cost(did,d,rooms,good,c,policy):
    nights=c["nights"]; people=c["travelers"]
    if nights==0: return {"total_stay_cost":0,"source":"당일치기 여행","available_options":[],"good_price_options":[]}
    dates=[date.fromisoformat(c["departure_date"])+timedelta(days=i) for i in range(nights)]
    best={}
    for r in rooms.get(did,[]):
        name=str(r.get("room_name","")); base=r.get("base_count"); mx=r.get("max_count")
        if not r.get("has_price") or re.search(r"도미토리|dormitory|침대당|1인당|대실",name,re.I): continue
        if not isinstance(base,(int,float)) or base<=0 or (mx and mx<base): continue
        ps=[]
        for day in dates:
            p=(r.get("prices") or {}).get("offseason_weekend" if day.weekday() in (4,5) else "offseason_weekday")
            if not isinstance(p,(int,float)) or p<=0: ps=[]; break
            ps.append(int(p))
        if not ps: continue
        total=ceil(people/base)*sum(ps); cid=str(r.get("contentid"))
        item={"contentid":cid,"accommodation_name":r.get("accommodation_name",""),"room_name":name,"total_stay_cost":total}
        if cid not in best or total<best[cid]["total_stay_cost"]: best[cid]=item
    tour=sorted(best.values(),key=lambda x:x["total_stay_cost"])
    good_by={}
    for b in good:
        if not _matches(b,d): continue
        for m in b.get("menus",[]):
            n=str(m.get("name","")); p=m.get("price")
            if not m.get("price_valid") or m.get("is_day_use") or not p or re.search(r"대실|성수기|비수기|특정일|공휴일|도미토리|1인당|추가요금|시간|평일|주중|주말|금요일|토요일|일요일",n): continue
            cap=re.search(r"(\d+)\s*인(?:실|기준)",n)
            if not cap: continue
            total=int(p)*ceil(people/int(cap.group(1)))*nights; bid=str(b.get("id"))
            item={"business_id":bid,"business_name":b.get("name",""),"room_name":n,"total_stay_cost":total}
            if bid not in good_by or total<good_by[bid]["total_stay_cost"]: good_by[bid]=item
    good_options=sorted(good_by.values(),key=lambda x:x["total_stay_cost"])
    if len(tour)>=policy["min_stay_businesses"]: chosen,source=tour,"TourAPI 등록 객실 요금 기반"
    elif len(good_options)>=policy["min_stay_businesses"]: chosen,source=good_options,"착한가격업소 등록 숙박 가격 기반"
    else:
        total=policy["fallback_room_price"]*ceil(people/policy["people_per_room"])*nights
        return {"total_stay_cost":total,"source":"기본 숙박 예산 계획값 (가격 표본 부족)","available_options":tour,"good_price_options":good_options}
    return {"total_stay_cost":int(median([x["total_stay_cost"] for x in chosen])),"source":source,"available_options":tour,"good_price_options":good_options}

def _transport_cost(origin,d,facilities,cache,c):
    """Prefer requested dates; use nearest cached dates only as fare estimates."""
    from bisect import bisect_left
    from .tago_collection import normalize_schedule
    wanted={"outbound":c["departure_date_tago"],"inbound":c["return_date_tago"]}
    buckets={"outbound":{},"inbound":{}}
    for key,entry in cache.items():
        parts=key.split("|")
        if len(parts)!=4: continue
        service,dep,arr,day=parts
        try: ref_day=datetime.strptime(day,"%Y%m%d").date()
        except ValueError: continue
        for direction in buckets:
            a=facilities.get(origin if direction=="outbound" else d["city"],{}).get(service,[])
            b=facilities.get(d["city"] if direction=="outbound" else origin,{}).get(service,[])
            if dep not in {str(x.get("id")) for x in a} or arr not in {str(x.get("id")) for x in b}: continue
            target=datetime.strptime(wanted[direction],"%Y%m%d").date()
            for row in entry.get("rows",[]):
                option=normalize_schedule(row,service,day)
                if not option: continue
                dt=datetime.fromisoformat(option["departure_time"]); at=datetime.fromisoformat(option["arrival_time"])
                if dt.date()!=ref_day or at.date()!=ref_day: continue
                lo,hi=("06:00","14:00") if direction=="outbound" else ("16:00","23:59")
                if dt.strftime("%H:%M")<lo or at.strftime("%H:%M")>hi: continue
                shift=target-ref_day
                buckets[direction].setdefault(day,[]).append((option["price"],dt+shift,at+shift,row))
    def best_pair(out,back):
        back=sorted(back,key=lambda x:x[1])
        times=[x[1] for x in back]
        suffix=[None]*len(back)
        for i in range(len(back)-1,-1,-1):
            suffix[i]=back[i] if i==len(back)-1 or back[i][0]<=suffix[i+1][0] else suffix[i+1]
        best=None
        for o in out:
            i=bisect_left(times,o[2]+timedelta(hours=4))
            if i<len(back):
                pair=(o,suffix[i])
                if best is None or sum(x[0] for x in pair)<sum(x[0] for x in best): best=pair
        return best
    def dates(direction):
        target=datetime.strptime(wanted[direction],"%Y%m%d")
        return sorted(buckets[direction],key=lambda day:abs((datetime.strptime(day,"%Y%m%d")-target).days))
    best=None
    for od in dates("outbound"):
        for bd in dates("inbound"):
            pair=best_pair(buckets["outbound"][od],buckets["inbound"][bd])
            if pair:
                best=(od,bd,pair); break
        if best: break
    if not best: return {"available":False,"total_transport_cost":None,"source":"TAGO 왕복 참고 운임 미확보","best_option":None}
    od,bd,(o,b)=best
    reference=od!=wanted["outbound"] or bd!=wanted["inbound"]
    source=f"TAGO 참고 날짜 운임 추정 (가는 편 {od}, 오는 편 {bd}; 실제 예약 운임 아님)" if reference else "요청 날짜 TAGO 캐시 운임"
    return {"available":True,"total_transport_cost":(o[0]+b[0])*c["travelers"],"price_per_person":o[0]+b[0],"source":source,"is_reference":reference,"best_option":None if reference else {"outbound":o[3],"inbound":b[3]}}

def _total_cost(did,d,food,good,rooms,facilities,cache,c,policy):
    f=_food_cost(d,food,c,policy); s=_stay_cost(did,d,rooms,good,c,policy); t=_transport_cost(c["departure_city"],d,facilities,cache,c)
    activity=policy["activity_per_person_day"]*c["travelers"]*c["days"]
    local=policy["local_transport_per_person_day"]*c["travelers"]*c["days"]
    subtotal0=f["total_food_cost"]+s["total_stay_cost"]+activity+local; tc=t["total_transport_cost"]
    if tc is None: subtotal=reserve=total=remaining=within=None
    else:
        subtotal=subtotal0+tc; reserve=ceil(subtotal*policy["reserve_rate"]); total=subtotal+reserve
        remaining=c["total_budget"]-total; within=total<=c["total_budget"]
    return {"food_cost":f["total_food_cost"],"stay_cost":s["total_stay_cost"],"transport_cost":tc,"activity_cost":activity,"local_transport_cost":local,"subtotal":subtotal,"reserve":reserve,"total_cost":total,"remaining_budget":remaining,"within_budget":within,"cost_complete":total is not None,"food_details":f,"stay_details":s,"transport_details":t,"sources":{"food":f["source"],"stay":s["source"],"transport":t["source"],"activity":"기본 예산 계획값","local_transport":"기본 예산 계획값"}}

def rank_destination_candidates(candidates):
    groups={"within_budget":[],"over_budget":[],"unknown_budget":[]}
    for c in candidates:
        x=dict(c)
        if not x["cost_complete"] or x["total_cost"] is None: x["budget_status"]="unknown"; groups["unknown_budget"].append(x); continue
        x["budget_gap"]=max(0,x["total_cost"]-x["budget"]); x["budget_usage_rate"]=x["total_cost"]/x["budget"]
        x["budget_status"]="within_budget" if x["within_budget"] else "over_budget"; groups[x["budget_status"]].append(x)
    groups["within_budget"].sort(key=lambda x:(-x["similarity"],x["total_cost"]))
    groups["over_budget"].sort(key=lambda x:(x["budget_gap"],-x["similarity"]))
    groups["unknown_budget"].sort(key=lambda x:-x["similarity"])
    return groups

def generate_budget_alternatives(candidate,conditions,policy):
    if not candidate["cost_complete"] or candidate["within_budget"]: return []
    cost=candidate["cost_details"]; strategies=[]
    saving=cost["activity_cost"]//2
    if saving: strategies.append({"description":"무료 관광 활동 중심으로 계획","saving":saving})
    opts=cost["stay_details"].get("available_options",[])+cost["stay_details"].get("good_price_options",[])
    if opts:
        cheap=min(opts,key=lambda x:x["total_stay_cost"]); saving=cost["stay_cost"]-cheap["total_stay_cost"]
        if saving>0: strategies.append({"description":"저렴한 숙박시설 선택: "+str(cheap.get("accommodation_name",cheap.get("business_name",""))),"saving":saving,"selected_option":cheap})
    if conditions["meal_count"]:
        saving=max(0,cost["food_details"]["meal_price"]-3000)*conditions["travelers"]
        if saving: strategies.append({"description":"외식 1회를 도시락으로 대체","saving":saving})
    results=[]
    for n in range(1,len(strategies)+1):
        for combo in combinations(strategies,n):
            subtotal=cost["subtotal"]-sum(x["saving"] for x in combo); total=subtotal+ceil(subtotal*policy["reserve_rate"])
            results.append({"destination_id":candidate["destination_id"],"city":candidate["city"],"strategies":list(combo),"strategy_count":n,"original_cost":candidate["total_cost"],"adjusted_cost":total,"total_saving":candidate["total_cost"]-total,"remaining_budget":candidate["budget"]-total,"within_budget":total<=candidate["budget"],"requires_confirmation":True})
    return sorted(results,key=lambda x:(not x["within_budget"],max(0,-x["remaining_budget"]),x["strategy_count"],x["adjusted_cost"]))

def discover(data_dir,request,meal_count=None,policy=None):
    policy={**COST_POLICY,**(policy or {})}; c=configure_meal_count(normalize_trip_request(request),meal_count)
    profiles=load_destination_profiles(data_dir); emb=load_destination_embeddings(data_dir)
    q=embed_texts([c["travel_preference"]],model=emb["model"])[0]; sims=[]
    for rec in emb["records"]:
        did=str(rec["id"])
        if did not in profiles: continue
        p=profiles[did]; sims.append({"destination_id":did,"city":rec.get("city",p.get("city","")),"similarity":cosine_similarity(q,rec["embedding"]),"moods":p.get("moods",[]),"summary":p.get("summary",""),"profile":p})
    registry={str(x["destination_id"]):x for x in load_destination_registry(data_dir)}
    food=load_json(data_dir/"good_price_food.json",default=[]); good=load_json(data_dir/"good_price_stay.json",default=[])
    rooms=load_json(data_dir/"regional_room_records.json",default={}); facilities=load_json(data_dir/"city_transport_index.json",default={}); cache=load_json(data_dir/"transport_schedule_cache.json",default={})
    candidates=[]
    for sim in sims:
        did=sim["destination_id"]; d=registry.get(did)
        if not d: continue
        cost=_total_cost(did,d,food,good,rooms,facilities,cache,c,policy)
        candidates.append({**sim,"province":d["province"],"budget":c["total_budget"],"total_cost":cost["total_cost"],"remaining_budget":cost["remaining_budget"],"within_budget":cost["within_budget"],"cost_complete":cost["cost_complete"],"cost_details":cost})
    ranked=rank_destination_candidates(candidates); alternatives={}; feasible=[]
    for item in ranked["over_budget"]:
        opts=generate_budget_alternatives(item,c,policy); alternatives[item["destination_id"]]=opts
        valid=[x for x in opts if x["within_budget"]]
        if valid: feasible.append(valid[0])
    simidx={x["destination_id"]:x["similarity"] for x in candidates}
    feasible.sort(key=lambda x:(-simidx[x["destination_id"]],x["strategy_count"],x["adjusted_cost"]))
    return {"trip_conditions":c,"candidates":candidates,"recommendations":ranked["within_budget"],"over_budget":ranked["over_budget"],"unknown_budget":ranked["unknown_budget"],"budget_alternatives":alternatives,"feasible_alternatives":feasible,"recommendation_count":len(ranked["within_budget"])}

RECOMMENDATION_EXPLANATION_PROMPT = """
너는 대학생을 위한 국내 여행 추천 서비스의 친절한 여행 안내 Agent다.
제공된 사용자 조건과 추천 결과만 근거로 추천 이유를 작성한다.
Python이 결정한 순위와 비용을 바꾸지 말고, 입력에 없는 관광지·가격·운영시간·예약 가능 여부를 만들지 않는다.
기본 추천과 비용 절감 대안을 구분한다. JSON으로 intro, recommendations, budget_alternatives를 반환한다.
recommendations와 budget_alternatives의 각 원소는 destination_id와 100~200자 reason을 가진다.
"""

def generate_recommendation_explanation(result, model=None):
    """Port Colab Cell 185: explain deterministic recommendations without changing rank/cost."""
    import json
    from openai import OpenAI
    from .config import require_secret
    conditions=result["trip_conditions"]
    def evidence(item, alternative=False):
        base={"destination_id":item["destination_id"],"city":item["city"],"summary":item.get("summary",""),"moods":item.get("moods",[])}
        if alternative:
            base.update({"original_cost":item.get("original_cost"),"adjusted_cost":item.get("adjusted_cost"),"strategies":[x.get("description","") for x in item.get("strategies",[])]})
        else:
            base.update({"total_cost":item.get("total_cost"),"remaining_budget":item.get("remaining_budget"),"highlights":item.get("profile",{}).get("highlights",[])})
        return base
    payload={"trip_conditions":{k:conditions.get(k) for k in ("departure_city","departure_date","return_date","travelers","total_budget","travel_preference")},"recommendations":[evidence(x) for x in result.get("recommendations",[])],"budget_alternatives":[evidence(x,True) for x in result.get("feasible_alternatives",[])]}
    client=OpenAI(api_key=require_secret("OPENAI_API_KEY"),timeout=45,max_retries=1)
    response=client.chat.completions.create(model=model or __import__("os").getenv("DDEONAJA_CHAT_MODEL","gpt-6.1-terra"),response_format={"type":"json_object"},messages=[{"role":"system","content":RECOMMENDATION_EXPLANATION_PROMPT},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}])
    parsed=json.loads(response.choices[0].message.content or "{}")
    validated={"intro":str(parsed.get("intro") or "여행 조건과 예산을 바탕으로 여행지를 비교했어요."),"recommendations":[],"budget_alternatives":[]}
    for group,source in (("recommendations",result.get("recommendations",[])),("budget_alternatives",result.get("feasible_alternatives",[]))):
        reasons={str(x.get("destination_id")):str(x.get("reason","")) for x in parsed.get(group,[]) if isinstance(x,dict)}
        for original in source:
            item=dict(original); item["reason"]=reasons.get(str(original["destination_id"]),original.get("summary","제공된 지역 데이터에 근거한 추천입니다."))
            validated[group].append(item)
    return validated
