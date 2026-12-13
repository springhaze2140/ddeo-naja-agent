"""Run the Colab-derived data collection pipeline as an administrator."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from backend.data_pipeline import refresh_data_pipeline

def main():
    parser=argparse.ArgumentParser(description="Refresh 떠나자 travel datasets")
    parser.add_argument("--good-price-csv",required=True,help="행정안전부 착한가격업소 원본 CSV")
    parser.add_argument("--data-dir",default="data",help="여행 데이터 출력 디렉터리")
    parser.add_argument("--use-region-cache",action="store_true",help="기존 지역 관광 데이터 캐시 재사용")
    parser.add_argument("--skip-details",action="store_true",help="TourAPI 상세 소개문 갱신 생략")
    parser.add_argument("--skip-profiles",action="store_true",help="LLM Destination Profile 갱신 생략")
    parser.add_argument("--skip-embeddings",action="store_true",help="Embedding 및 ChromaDB 갱신 생략")
    args=parser.parse_args()
    report=refresh_data_pipeline(
        data_dir=Path(args.data_dir),
        good_price_csv=Path(args.good_price_csv),
        refresh_regions=not args.use_region_cache,
        refresh_details=not args.skip_details,
        collect_profiles=not args.skip_profiles,
        build_vectors=not args.skip_embeddings,
    )
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report.get("errors"):
        raise SystemExit("일부 데이터 수집 단계에서 오류가 발생했습니다. pipeline_report.json을 확인하세요.")

if __name__=="__main__":
    main()
