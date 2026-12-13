"""TAGO city station and terminal index, ported from Colab Cells 149-153."""
from __future__ import annotations
import time
from urllib.parse import unquote
import requests
from .config import get_secret

BASE="https://apis.data.go.kr/1613000"
CITY_CONFIG={
"서울":{"train_region":"서울","station_names":["서울","용산","청량리","영등포","수서","상봉"],"bus_keywords":["서울","동서울"]},
"강릉시":{"train_region":"강원","station_names":["강릉","정동진"],"bus_keywords":["강릉"]},
"속초시":{"train_region":None,"station_names":[],"bus_keywords":["속초"]},
"춘천시":{"train_region":"강원","station_names":["춘천","남춘천"],"bus_keywords":["춘천"]},
"전주시":{"train_region":"전북","station_names":["전주"],"bus_keywords":["전주"]},
"경주시":{"train_region":"경북","station_names":["경주","신경주"],"bus_keywords":["경주"]},
"여수시":{"train_region":"전남","station_names":["여수EXPO","여천"],"bus_keywords":["여수","여천"]},
"군산시":{"train_region":"전북","station_names":["군산"],"bus_keywords":["군산"]},
"통영시":{"train_region":None,"station_names":[],"bus_keywords":["통영"]},
}
SERVICES={"train":("TrainInfo","TAGO_TRAIN_API_KEY"),"express_bus":("ExpBusInfo","TAGO_EXPRESS_BUS_API_KEY"),"intercity_bus":("SuburbsBusInfo","TAGO_INTERCITY_BUS_API_KEY")}
REGION_ALIASES={"전북":["전북","전라북"],"경북":["경북","경상북"],"전남":["전남","전라남","전남광주"]}

def tago_request(service,endpoint,**params):
    api_service,key_name=SERVICES[service]; key=get_secret(key_name)
    if not key: raise RuntimeError("TAGO API Key가 없습니다: "+key_name)
    response=requests.get(f"{BASE}/{api_service}/{endpoint}",params={"serviceKey":unquote(str(key).strip()),"_type":"json","numOfRows":100,"pageNo":1,**params},timeout=30)
    response.raise_for_status()
    try: payload=response.json()["response"]
    except (ValueError,KeyError,TypeError) as exc: raise RuntimeError(f"TAGO {service}/{endpoint} JSON 오류") from exc
    header=payload.get("header",{})
    if str(header.get("resultCode")) not in {"0","00","0000"}: raise RuntimeError(f"TAGO {service}/{endpoint}: {header.get('resultMsg',header.get('resultCode'))}")
    body=payload.get("body") or {}; items=body.get("items") or {}; rows=items.get("item",[]) if isinstance(items,dict) else []
    if isinstance(rows,dict): rows=[rows]
    rows=rows or []
    return rows,int(body.get("totalCount") or len(rows))

def tago_fetch_all(service,endpoint,**params):
    """Paginate against response.body.totalCount (not a field on the first row)."""
    params=dict(params); params.pop("pageNo",None); params.pop("numOfRows",None)
    results=[]; page=1
    while page<=100:
        rows,total=tago_request(service,endpoint,pageNo=page,numOfRows=100,**params)
        results.extend(rows)
        if len(results)>=total: break
        if not rows: raise RuntimeError("TAGO 페이지 조회 중 데이터 누락")
        page+=1; time.sleep(.1)
    if page>100: raise RuntimeError("TAGO 페이지 조회 한도 초과")
    return results

def normalize_station_name(name):
    return str(name or "").strip().removesuffix("역").upper().replace(" ","")

def collect_city_transport_index():
    train_cities=tago_fetch_all("train","GetCtyCodeList")
    station_cache={}; bus_cache={}; index={}; errors=[]
    for city,config in CITY_CONFIG.items():
        index[city]={"train":[],"express_bus":[],"intercity_bus":[]}
        region=config["train_region"]
        if region:
            aliases=REGION_ALIASES.get(region,[region])
            matches=[x for x in train_cities if any(a in str(x.get("cityname","")) for a in aliases)]
            if len(matches)!=1:
                errors.append({"city":city,"service":"train","error":"TAGO 광역 지역코드 매칭 실패"})
            else:
                code=str(matches[0]["citycode"])
                try:
                    if code not in station_cache: station_cache[code]=tago_fetch_all("train","GetCtyAcctoTrainSttnList",cityCode=code)
                    wanted={normalize_station_name(x) for x in config["station_names"]}; found={}
                    for row in station_cache[code]:
                        if normalize_station_name(row.get("nodename")) in wanted:
                            sid=str(row.get("nodeid") or "")
                            if sid: found[sid]={"id":sid,"name":row.get("nodename",""),"type":"train"}
                    index[city]["train"]=list(found.values())
                except Exception as exc: errors.append({"city":city,"service":"train","error":str(exc)})
        for service,endpoint in (("express_bus","GetExpBusTrminlList"),("intercity_bus","GetSuberbsBusTrminlList")):
            found={}
            for keyword in config["bus_keywords"]:
                key=(service,keyword)
                try:
                    if key not in bus_cache: bus_cache[key]=tago_fetch_all(service,endpoint,terminalNm=keyword)
                    for row in bus_cache[key]:
                        tid=str(row.get("terminalId") or ""); name=str(row.get("terminalNm") or "")
                        if tid and keyword in name: found[tid]={"id":tid,"name":name,"type":service}
                except Exception as exc: errors.append({"city":city,"service":service,"keyword":keyword,"error":str(exc)})
            index[city][service]=list(found.values())
    return index,errors
