"""Small live TourAPI smoke test for a Gangneung trip only.

This intentionally does not enumerate all destinations, collect TAGO schedules,
build embeddings, or modify the production dataset.
"""
from __future__ import annotations
import argparse
import json
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

from backend.data_pipeline import (
    tour_fetch_all,
    collect_region_tour_data,
    collect_tour_detail,
    normalize_place,
    save_json_atomic,
)

def find_gangneung_region():
    provinces=tour_fetch_all("ldongCode2",lDongListYn="N")
    matches=[x for x in provinces if str(x.get("name","")) in {"강원특별자치도","강원도"}]
    if len(matches)!=1:
        raise RuntimeError(f"강원특별자치도 광역 코드 매칭 실패: {len(matches)}개")
    province=matches[0]
    cities=tour_fetch_all("ldongCode2",lDongListYn="N",lDongRegnCd=str(province["code"]))
    matches=[x for x in cities if str(x.get("name","")).strip()=="강릉시"]
    if len(matches)!=1:
        raise RuntimeError(f"강릉시 시군구 코드 매칭 실패: {len(matches)}개")
    city=matches[0]
    return {
        "province":str(province["name"]),
        "city":str(city["name"]),
        "legal_area_code":str(province["code"]),
        "legal_sigungu_code":str(city["code"]),
        "destination_id":f'{province["code"]}_{city["code"]}',
        "subregions":[],
    }

def run_smoke_test(output_dir:Path,departure_date:str,return_date:str,max_details:int=5):
    start=date.fromisoformat(departure_date); end=date.fromisoformat(return_date)
    if end<start: raise ValueError("귀가일은 출발일보다 빠를 수 없습니다.")
    if not 1<=max_details<=10: raise ValueError("상세 소개문 조회 수는 1~10개로 제한됩니다.")
    output_dir.mkdir(parents=True,exist_ok=True)
    report={
        "test":"Gangneung TourAPI smoke test",
        "trip":{"origin":"서울","destination":"강릉시","departure_date":start.isoformat(),"return_date":end.isoformat()},
        "started_at":datetime.now(timezone.utc).isoformat(),
        "api_calls":{"region_codes":0,"area_based":0,"detail_common":0},
        "errors":[],
    }

    provinces=tour_fetch_all("ldongCode2",lDongListYn="N")
    report["api_calls"]["region_codes"]+=1
    p=[x for x in provinces if str(x.get("name","")) in {"강원특별자치도","강원도"}]
    if len(p)!=1: raise RuntimeError(f"강원 광역 코드 조회 실패: {len(p)}개")
    cities=tour_fetch_all("ldongCode2",lDongListYn="N",lDongRegnCd=str(p[0]["code"]))
    report["api_calls"]["region_codes"]+=1
    g=[x for x in cities if str(x.get("name","")).strip()=="강릉시"]
    if len(g)!=1: raise RuntimeError(f"강릉시 코드 조회 실패: {len(g)}개")
    region={"province":str(p[0]["name"]),"city":str(g[0]["name"]),
      "legal_area_code":str(p[0]["code"]),"legal_sigungu_code":str(g[0]["code"]),
      "destination_id":f'{p[0]["code"]}_{g[0]["code"]}',"subregions":[]}
    rows=collect_region_tour_data(region,existing=None,extra_keywords=[])
    report["api_calls"]["area_based"]+=1
    save_json_atomic(output_dir/"gangneung_tour_raw.json",rows)

    normalized=[]; detail_cache={}
    eligible=[x for x in rows if str(x.get("contenttypeid","")) in {"12","14","15","25","28","32","38","39"}]
    for row in eligible:
        cid=str(row.get("contentid") or "")
        if not cid: continue
        type_id=str(row.get("contenttypeid"))
        detail={}
        if type_id in {"12","14","28"} and len(detail_cache)<max_details:
            try:
                detail=collect_tour_detail(cid)
                report["api_calls"]["detail_common"]+=1
                detail_cache[cid]=detail
            except Exception as exc:
                report["errors"].append({"contentid":cid,"stage":"detail_common","error":str(exc)})
        normalized.append(normalize_place(row,region,detail))
    save_json_atomic(output_dir/"gangneung_places.json",normalized)
    save_json_atomic(output_dir/"gangneung_detail_cache.json",detail_cache)
    report["counts"]={
        "raw_places":len(rows),
        "normalized_places":len(normalized),
        "attractions":sum(x["type"]=="attraction" for x in normalized),
        "culture":sum(x["type"]=="culture" for x in normalized),
        "food":sum(x["type"]=="food" for x in normalized),
        "accommodation":sum(x["type"]=="accommodation" for x in normalized),
        "detail_records":len(detail_cache),
        "with_coordinates":sum(bool(x["has_coordinates"]) for x in normalized),
        "with_meaningful_overview":sum(bool(x["has_meaningful_overview"]) for x in normalized),
        "recommendable":sum(bool(x["recommendable"]) for x in normalized),
    }
    report["finished_at"]=datetime.now(timezone.utc).isoformat()
    report["status"]="PASS" if rows and normalized else "FAIL"
    save_json_atomic(output_dir/"tour_api_smoke_test_report.json",report)
    if report["status"]!="PASS": raise RuntimeError("강릉 TourAPI 조회 결과가 비어 있습니다.")
    return report

def main():
    today=date.today()
    parser=argparse.ArgumentParser(description="Gangneung-only live TourAPI smoke test")
    parser.add_argument("--departure-date",default=today.isoformat())
    parser.add_argument("--return-date",default=(today+timedelta(days=1)).isoformat())
    parser.add_argument("--max-details",type=int,default=5)
    parser.add_argument("--output-dir",default="data/refreshed/tour_api_smoke_test")
    args=parser.parse_args()
    report=run_smoke_test(Path(args.output_dir),args.departure_date,args.return_date,args.max_details)
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
