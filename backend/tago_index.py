"""TAGO facility-index collection ported from Colab Cells 149-153."""
from __future__ import annotations
import time
from urllib.parse import unquote
import requests
from .config import get_secret

BASE = "https://apis.data.go.kr/1613000"
CITY_CONFIG = {
    "서울": {"train_region":"서울","stations":["서울","용산","청량리","영등포","수서","상봉"],"bus":["서울","동서울"]},
    "강릉시": {"train_region":"강원","stations":["강릉","정동진"],"bus":["강릉"]},
    "속초시": {"train_region":None,"stations":[],"bus":["속초"]},
    "춘천시": {"train_region":"강원","stations":["춘천","남춘천"],"bus":["춘천"]},
    "전주시": {"train_region":"전북","stations":["전주"],"bus":["전주"]},
    "경주시": {"train_region":"경북","stations":["경주","신경주"],"bus":["경주"]},
    "여수시": {"train_region":"전남","stations":["여수EXPO","여천"],"bus":["여수","여천"]},
    "군산시": {"train_region":"전북","stations":["군산"],"bus":["군산"]},
    "통영시": {"train_region":None,"stations":[],"bus":["통영"]},
}
SERVICES = {
    "train":("TrainInfo","TAGO_TRAIN_API_KEY"),
    "express_bus":("ExpBusInfo","TAGO_EXPRESS_BUS_API_KEY"),
    "intercity_bus":("SuburbsBusInfo","TAGO_INTERCITY_BUS_API_KEY"),
}
REGION_ALIASES = {"전북":["전북","전라북"],"경북":["경북","경상북"],"전남":["전남","전라남","전남광주"]}

def _request(service, endpoint, **params):
    api_service,key_name=SERVICES[service]
    key=get_secret(key_name)
    if not key: raise RuntimeError("TAGO API Key가 없습니다: "+key_name)
    response=requests.get(
        f"{BASE}/{api_service}/{endpoint}",
        params={"serviceKey":unquote(str(key).strip()),"_type":"json","numOfRows":100,"pageNo":1,**params},
        timeout=30,
    )
    response.raise_for_status()
    payload=response.json().get("response",{})
    header=payload.get("header",{})
    if str(header.get("resultCode")) not in {"0","00","0000"}:
        raise RuntimeError(f"TAGO {service} 오류: {header.get('resultMsg',header.get('resultCode'))}")
    body=payload.get("body") or {}
    items=body.get("items") or {}
    rows=items.get("item",[]) if isinstance(items,dict) else []
    if isinstance(rows,dict): rows=[rows]
    return rows or []

def _all(service,endpoint,**params):
    rows=[]
    for page in range(1,51):
        batch=_request(service,endpoint,pageNo=page,numOfRows=100,**params)
        rows.extend(batch)
        if not batch or len(rows)>=int(batch[0].get("totalCount") or len(rows)): break
        time.sleep(.1)
    return rows

def _normal_station(name):
    return str(name or "").strip().removesuffix("역").upper().replace(" ","")

def collect_city_transport_index():
    """Build city -> train stations / express terminals / intercity terminals."""
    train_cities=_all("train","GetCtyCodeList")
    city_index={}
    errors=[]
    region_cache={}
    for city,config in CITY_CONFIG.items():
        city_index[city]={"train":[],"express_bus":[],"intercity_bus":[]}
        region=config["train_region"]
        if region:
            aliases=REGION_ALIASES.get(region,[region])
            matches=[row for row in train_cities if any(alias in str(row.get("cityname","")) for alias in aliases)]
            if len(matches)==1:
                code=str(matches[0]["citycode"])
                if code not in region_cache:
                    region_cache[code]=_all("train","GetCtyAcctoTrainSttnList",cityCode=code)
                wanted={_normal_station(x) for x in config["stations"]}
                found={}
                for row in region_cache[code]:
                    if _normal_station(row.get("nodename")) in wanted:
                        sid=str(row.get("nodeid") or "")
                        if sid: found[sid]={"id":sid,"name":row.get("nodename",""),"type":"train"}
                city_index[city]["train"]=list(found.values())
            else:
                errors.append({"city":city,"service":"train","error":"광역 도시코드 매칭 실패"})
        for service,endpoint in (("express_bus","GetExpBusTrminlList"),("intercity_bus","GetSuberbsBusTrminlList")):
            found={}
            for keyword in config["bus"]:
                try:
                    for row in _all(service,endpoint,terminalNm=keyword):
                        tid=str(row.get("terminalId") or "")
                        name=str(row.get("terminalNm") or "")
                        if tid and keyword in name:
                            found[tid]={"id":tid,"name":name,"type":service}
                except Exception as exc:
                    errors.append({"city":city,"service":service,"keyword":keyword,"error":str(exc)})
                time.sleep(.1)
            city_index[city][service]=list(found.values())
    return city_index,errors
