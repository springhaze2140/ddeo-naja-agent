"""Run the Colab-derived travel data refresh as an administrator."""
from __future__ import annotations
import argparse
import json
import tempfile
from pathlib import Path
from backend.data_pipeline import refresh_data_pipeline, _process_good_price_csv

DEFAULT_CSV = "행정안전부_착한가격업소 현황_20260930.csv"

def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description="Refresh 떠나자 travel datasets")
    parser.add_argument("--good-price-csv",default=str(root/DEFAULT_CSV),help="기본값: 저장소 루트의 착한가격업소 CSV")
    parser.add_argument("--validate-only",action="store_true",help="CSV 형식과 음식점·숙박 분리만 검사하고 외부 API는 호출하지 않음")
    parser.add_argument("--data-dir",default=str(root/"data"/"refreshed"),help="갱신 결과를 저장할 별도 디렉터리")
    parser.add_argument("--use-region-cache",action="store_true",help="기존 지역 관광 데이터 캐시 재사용")
    parser.add_argument("--skip-details",action="store_true",help="TourAPI 상세 소개문 갱신 생략")
    parser.add_argument("--skip-profiles",action="store_true",help="LLM Destination Profile 갱신 생략")
    parser.add_argument("--skip-embeddings",action="store_true",help="Embedding 및 ChromaDB 갱신 생략")
    parser.add_argument("--skip-tago-index",action="store_true",help="TAGO 역·터미널 인덱스 수집 생략")
    parser.add_argument("--transport-departure-date", help="TAGO 운행정보 수집 출발일 YYYY-MM-DD")
    parser.add_argument("--transport-return-date", help="TAGO 운행정보 수집 귀가일 YYYY-MM-DD")
    parser.add_argument("--transport-origin-city", default="서울", help="TAGO 운행정보 수집 출발 도시")
    args=parser.parse_args()
    csv_path=Path(args.good_price_csv).expanduser().resolve()
    if not csv_path.is_file():
        raise SystemExit(f"착한가격업소 CSV를 찾을 수 없습니다: {csv_path}")
    if args.validate_only:
        with tempfile.TemporaryDirectory(prefix="ddeo-csv-check-") as temp_dir:
            counts = _process_good_price_csv(csv_path, Path(temp_dir))
            food = json.loads((Path(temp_dir)/"good_price_food.json").read_text(encoding="utf-8"))
            stay = json.loads((Path(temp_dir)/"good_price_stay.json").read_text(encoding="utf-8"))
            print(json.dumps({
                "csv_path": str(csv_path),
                "food_businesses": counts["food"],
                "stay_businesses": counts["stay"],
                "food_records_with_menus": sum(bool(x["menus"]) for x in food),
                "stay_records_with_menus": sum(bool(x["menus"]) for x in stay),
                "validation": "PASS",
            }, ensure_ascii=False, indent=2))
        return
    report=refresh_data_pipeline(
        data_dir=Path(args.data_dir),
        good_price_csv=csv_path,
        refresh_regions=not args.use_region_cache,
        refresh_details=not args.skip_details,
        collect_profiles=not args.skip_profiles,
        build_vectors=not args.skip_embeddings,
        collect_tago_index=not args.skip_tago_index,
        transport_departure_date=args.transport_departure_date,
        transport_return_date=args.transport_return_date,
        transport_origin_city=args.transport_origin_city,
    )
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report.get("errors"):
        raise SystemExit("일부 수집 단계에서 오류가 있습니다. pipeline_report.json을 확인하세요.")

if __name__=="__main__":
    main()
