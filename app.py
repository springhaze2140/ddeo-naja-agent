from __future__ import annotations

from datetime import date, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import streamlit as st

from backend.data_loader import (
    data_inventory, get_data_dir, extract_travel_data_archive,
    validate_data_directory, load_destination_registry, load_json,
    restore_bundled_travel_data,
)
from backend.travel_service import load_and_prepare_destination
from backend.restaurants import filter_food_catalog
from backend.attractions import filter_attractions
from backend.accommodation import filter_accommodation_catalog
from backend.cart import create_travel_cart, add_or_update_cart_item, remove_cart_item, calculate_cart_budget
from backend.transport import search_round_trip_transport
from backend.knapsack import build_food_knapsack_candidates, solve_01_knapsack
from backend.rag import open_tour_collection, search_tour_places, rerank_tour_places
from backend.route_planner import optimize_selected_attractions
from backend.config import get_secret
from backend.discovery import discover, generate_recommendation_explanation
from backend.graph import optimize_visit_order, build_itinerary
from components.odsay_web_component import odsay_web_route_component

st.set_page_config(
    page_title="떠나자 | 나만의 여행 플래너",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Jua&family=Nunito:wght@400;500;600;700;800&display=swap');
.stApp { background: #FFFFFF; color: #292633; font-family: 'Nunito','Jua',sans-serif; }
.block-container { max-width: 1180px; padding-top: 2rem; }
div[data-testid="stMetric"] {
    background: #FFFFFF; border: 1px solid #ECECF2;
    padding: 1rem; border-radius: 15px;
}
div.stButton > button[kind="primary"] {
    border: 0; background: linear-gradient(100deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%);
    color: #292633; font-family: 'Jua','Nunito',sans-serif; font-size: 1.25rem;
    font-weight: 700; border-radius: 999px; min-height: 3.7rem;
    box-shadow: 0 8px 22px rgba(190,160,220,.22);
}
div.stButton > button[kind="primary"]:hover {
    border: 0; filter: saturate(1.08); transform: translateY(-1px);
}
.caption-soft { color: #777789; font-size: .9rem; }
.onboarding-wrap { min-height: 68vh; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; padding:4rem 1rem 2rem; }
.onboarding-title { font-family:'Nunito',sans-serif !important; font-size:clamp(2.35rem,5.4vw,4.1rem); line-height:1.4; letter-spacing:-.045em; color:#302B3A; margin:0 0 1.1rem; font-weight:400; }
.onboarding-brand { font-family:'Jua','Nunito',sans-serif !important; background:linear-gradient(100deg,#F28DBD 0%,#B49AE8 34%,#82B9EC 67%,#75CFA8 100%); -webkit-background-clip:text; background-clip:text; color:transparent; display:inline-block; }
.onboarding-subtitle { font-family:'Nunito','Jua',sans-serif; font-size:clamp(1rem,2vw,1.22rem); line-height:1.8; color:#777181; font-weight:600; }
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] { min-height:5.8rem; letter-spacing:.04em; }
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] p,
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] span { font-family:'Nunito',sans-serif !important; font-size:2.8rem !important; line-height:1.15 !important; font-weight:800 !important; }
div[data-testid="stVerticalBlock"]:has(.onboarding-wrap) { gap: .5rem; }
</style>
""", unsafe_allow_html=True)

if not st.session_state.get("onboarding_started", False):
    st.markdown("""
    <div class="onboarding-wrap">
      <h1 class="onboarding-title">문득 삶이 낯설어질 땐<br><span class="onboarding-brand">떠나자</span></h1>
      <p class="onboarding-subtitle">예산에 맞춘 여행지 추천부터 실제 계획까지<br>나만의 국내 여행 준비</p>
    </div>
    """, unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.2, 1])
    with center:
        if st.button("출발", type="primary", use_container_width=True, key="onboarding_start"):
            st.session_state["onboarding_started"] = True
            st.rerun()
    st.stop()

# Load the repository-bundled ZIP from the deployed repository root.
@st.cache_resource(show_spinner="떠나자 여행 데이터를 준비하고 있어요...")
def _load_bundled_data_once():
    repo_root = Path(__file__).resolve().parent
    candidates = [
        repo_root / "data" / "travel_agent_final_20261213_014604.zip",
        Path.cwd() / "data" / "travel_agent_final_20261213_014604.zip",
    ]
    archive = next((p for p in candidates if p.is_file()), candidates[0])
    result = restore_bundled_travel_data(archive)
    result["archive_path_checked"] = str(archive)
    result["archive_exists"] = archive.is_file()
    return result

bundled_data = _load_bundled_data_once()
if bundled_data.get("available"):
    default_data_dir = Path(bundled_data["data_dir"])
else:
    default_data_dir = get_data_dir()

data_dir = Path(st.session_state.get("ddeo_data_dir", default_data_dir))
inventory = data_inventory(data_dir)
if inventory["available"] and validate_data_directory(data_dir)["valid"]:
    st.caption("여행 데이터 자동 연결 완료")
else:
    st.error("여행 데이터 자동 연결에 실패했습니다.")
    with st.expander("자동 연결 진단 정보"):
        st.json(bundled_data)
        st.write("확인한 ZIP 경로:", bundled_data.get("archive_path_checked"))
        st.write("ZIP 파일 존재:", bundled_data.get("archive_exists"))

with st.container(border=True):
    c2, c3 = st.columns(2)
    with c2:
        travelers = st.number_input("여행 인원", min_value=1, max_value=12, value=2)
    with c3:
        budget = st.number_input("총예산 (원)", min_value=10000, step=10000, value=300000)

    if inventory["available"] and (data_dir / "city_transport_index.json").exists():
        available_departure_cities = sorted(
            load_json(data_dir / "city_transport_index.json").keys()
        )
    else:
        available_departure_cities = ["서울"]
    origin_city = st.selectbox(
        "출발 도시",
        available_departure_cities,
        index=available_departure_cities.index("서울") if "서울" in available_departure_cities else 0,
    )

    d1, d2 = st.columns(2)
    with d1:
        start_date = st.date_input("출발일", value=date.today())
    with d2:
        end_date = st.date_input("귀가일", value=date.today() + timedelta(days=1))

    interests = st.multiselect(
        "여행 취향",
        ["바다", "자연·힐링", "역사·문화", "맛집 탐방", "사진·감성", "체험·액티비티", "도시 여행", "조용한 휴식"],
        default=["자연·힐링", "맛집 탐방"],
    )

    custom_preference = st.text_area("어떤 여행을 꿈꾸나요?", placeholder="예: 혼자 조용히 바다를 보며 걷고 싶어요")
    days = max(1, (end_date - start_date).days + 1)
    default_meals = 2 if days == 1 else days * 3 - 2
    meal_count = st.number_input("여행 중 식사 횟수", min_value=0, max_value=days * 3, value=min(default_meals, days * 3), step=1)
    discovery_signature = (origin_city, start_date.isoformat(), end_date.isoformat(), int(travelers), int(budget), tuple(interests), custom_preference, int(meal_count))
    if st.button("내 예산과 감성에 맞는 도시 추천", type="primary"):
        st.session_state.pop("discovery_result", None)
        try:
            request = {
                "departure_city": origin_city,
                "departure_date": start_date.isoformat(),
                "return_date": end_date.isoformat(),
                "travelers": int(travelers),
                "total_budget": int(budget),
                "selected_moods": interests,
                "custom_preference": custom_preference,
            }
            with st.spinner("도시 프로필 임베딩과 예상 여행비를 비교하고 있어요..."):
                result = discover(data_dir, request, meal_count=int(meal_count))
                try:
                    explanation = generate_recommendation_explanation(result)
                    reason_index = {x["destination_id"]: x.get("reason", "") for x in explanation["recommendations"]}
                    for candidate in result["recommendations"]:
                        candidate["reason"] = reason_index.get(candidate["destination_id"], candidate.get("summary", ""))
                    result["recommendation_intro"] = explanation["intro"]
                except Exception as explanation_error:
                    result["recommendation_intro"] = "여행 감성과 예상 비용을 바탕으로 도시를 비교했어요."
                    result["explanation_warning"] = type(explanation_error).__name__
            st.session_state["discovery_result"] = result
            st.session_state["discovery_signature"] = discovery_signature
        except Exception as exc:
            st.error(f"도시 추천 실패: {type(exc).__name__}: {exc}")

    result = st.session_state.get("discovery_result")
    if result and st.session_state.get("discovery_signature") == discovery_signature:
        st.caption("Colab에서 생성한 Destination Profile 및 Embedding을 재사용합니다. 식비·숙박비·활동비·현지 교통비·예비비를 추정하며, 왕복 운임은 요청 날짜와 일치하는 TAGO 캐시가 있을 때만 반영합니다.")
        st.write(result.get("recommendation_intro", "여행 조건을 바탕으로 도시를 비교했어요."))
        if result.get("explanation_warning"):
            st.caption("AI 설명 생성에 실패하여 저장된 도시 프로필 요약을 표시합니다.")
        st.subheader("예산 범위 내 추천")
        if result["recommendations"]:
            for candidate in result["recommendations"]:
                with st.container(border=True):
                    st.markdown("### " + candidate["city"])
                    st.write(candidate.get("reason") or candidate["summary"])
                    st.caption("여행 감성: " + ", ".join(candidate["moods"]) + " · 코사인 유사도 {:.3f}".format(candidate["similarity"]))
                    cost = candidate["cost_details"]
                    cols = st.columns(4)
                    cols[0].metric("예상 총비용", f"{candidate['total_cost']:,}원")
                    cols[1].metric("남은 예산", f"{candidate['remaining_budget']:,}원")
                    cols[2].metric("식비", f"{cost['food_cost']:,}원")
                    cols[3].metric("숙박비", f"{cost['stay_cost']:,}원")
                    st.caption("왕복 교통비: " + (f"{cost['transport_cost']:,}원" if cost["transport_cost"] is not None else "요청 날짜 캐시 미확보"))
                    st.caption("활동비 {0:,}원 · 현지 교통비 {1:,}원 · 예비비 {2:,}원".format(cost["activity_cost"], cost["local_transport_cost"], cost["reserve"]))
                    if st.button(candidate["city"] + " 선택", key="discover_pick_" + candidate["destination_id"]):
                        st.session_state["destination_choice"] = candidate["city"]
                        st.success(candidate["city"] + "을(를) 여행지로 선택했어요.")
        else:
            st.info("현재 데이터에서 왕복 운임까지 확인되어 예산을 충족하는 도시는 없습니다. 아래 예산 초과·비용 미확보 도시도 확인해 주세요.")

        if result["feasible_alternatives"]:
            st.subheader("비용 조정으로 예산을 맞출 수 있는 도시")
            for option in result["feasible_alternatives"]:
                with st.container(border=True):
                    st.markdown("**" + option["city"] + "**")
                    st.write("예상 비용: {:,}원 → {:,}원 (약 {:,}원 절감)".format(option["original_cost"], option["adjusted_cost"], option["total_saving"]))
                    st.write(" · ".join(x["description"] for x in option["strategies"]))
                    st.caption("절감안은 계획 가정이며 실제 숙박·식사 선택을 변경해야 반영됩니다.")

        if result["over_budget"]:
            with st.expander("예산을 초과하는 도시"):
                for candidate in result["over_budget"]:
                    st.write("{} · 예상 {:,}원 · 예산 초과 {:,}원 · 유사도 {:.3f}".format(candidate["city"], candidate["total_cost"], candidate["budget_gap"], candidate["similarity"]))

        if result["unknown_budget"]:
            with st.expander("비용 정보가 부족한 도시"):
                for candidate in result["unknown_budget"]:
                    st.write("{} · 유사도 {:.3f} · {}".format(candidate["city"], candidate["similarity"], candidate["cost_details"]["transport_details"]["source"]))

    elif st.session_state.get("discovery_result"):
        st.info("여행 조건이 바뀌었어요. 도시 추천을 다시 실행해 주세요.")
    city_options = [r["city"] for r in load_destination_registry(data_dir)] if (data_dir / "destination_registry.json").exists() else ["강릉시"]
    destination_label = st.selectbox("여행할 도시 선택 (직접 선택도 가능)", city_options, key="destination_choice")
    if st.button("여행 계획 시작하기", type="primary", use_container_width=True):
        if end_date <= start_date:
            st.error("귀가일은 출발일보다 뒤여야 합니다.")
        else:
            for state_key in ("active_catalogs", "active_destination_id", "active_destination", "travel_cart", "route_result", "route_destination", "round_trip_transport_result", "final_trip_schedule", "final_trip_schedule_destination", "rag_recommendations"):
                st.session_state.pop(state_key, None)
            st.session_state["trip_request"] = {
                "destination": destination_label,
                "origin_city": origin_city,
                "travelers": int(travelers),
                "budget": int(budget),
                "departure_date": start_date.isoformat(),
                "return_date": end_date.isoformat(),
                "interests": interests,
            }
            st.success("여행 조건을 저장했어요.")

if "trip_request" in st.session_state:
    req = st.session_state["trip_request"]
    st.subheader("현재 여행 조건")
    a, b, c = st.columns(3)
    a.metric("여행 지역", req["destination"])
    b.metric("인원", f'{req["travelers"]}명')
    c.metric("총예산", f'{req["budget"]:,}원')
    st.caption(f'{req["departure_date"]} ~ {req["return_date"]} · 취향: {", ".join(req["interests"]) or "미선택"}')

    if inventory["available"]:
        if st.button("선택 지역의 여행 데이터 불러오기"):
            try:
                # Registry IDs and display names come from the exported Colab dataset.
                registry = load_destination_registry(data_dir)
                destination = next(
                    (x for x in registry if x.get("city", "").startswith(req["destination"])),
                    None,
                )
                if destination is None:
                    st.error("선택한 지역이 데이터 Registry에 없습니다.")
                else:
                    conditions = {
                        "departure_date": req["departure_date"],
                        "return_date": req["return_date"],
                        "travelers": req["travelers"],
                    }
                    with st.spinner("지역별 관광·음식점·숙박 데이터를 불러오는 중..."):
                        data, catalogs = load_and_prepare_destination(
                            destination["destination_id"], conditions, data_dir=data_dir
                        )
                    st.session_state["active_catalogs"] = catalogs
                    st.session_state["active_city_transport_index"] = data["city_transport"]
                    st.session_state["active_destination"] = destination
                    st.session_state["active_destination_id"] = destination["destination_id"]
                    st.session_state["travel_cart"] = create_travel_cart(
                        destination_id=str(destination["destination_id"]),
                        destination_name=destination.get("city", req["destination"]),
                        budget=req["budget"],
                        travelers=req["travelers"],
                    )
                    st.success("지역 데이터 로딩 완료! 이제 관광지·음식점·숙박을 장바구니에 담을 수 있어요.")
            except Exception as exc:
                st.error(f"데이터 로딩 실패: {type(exc).__name__}: {exc}")

if "active_catalogs" in st.session_state:
    catalogs = st.session_state["active_catalogs"]
    st.divider()
    st.header(f"{catalogs['destination']['city']} 여행 탐색")

    tab_transport, tab_attractions, tab_food, tab_stays, tab_rag, tab_route, tab_itinerary = st.tabs(["왕복 교통편", "관광지", "음식점·메뉴", "숙박", "AI 취향 추천", "경로 최적화", "최종 일정표"])


    with tab_transport:
        st.subheader("왕복 교통편 선택")
        st.caption(f"{req['origin_city']} 출발 · {catalogs['destination']['city']} 도착 · {req['travelers']}명")
        st.write("선택한 날짜의 TAGO 실제 운행정보를 조회합니다. 가는 편과 돌아오는 편은 각각 선택할 수 있습니다.")
        if st.button("왕복 교통편 검색", key="search_round_trip_transport"):
            try:
                today_kst = __import__("datetime").datetime.now(ZoneInfo("Asia/Seoul")).date()
                same_day_outbound = date.fromisoformat(req["departure_date"]) == today_kst
                policy = {
                    "earliest_departure": "06:00",
                    # 당일 출발 검색은 현재 시각 이후의 운행편을 찾을 수 있도록 도착 제한을 완화합니다.
                    "latest_destination_arrival": "23:59" if same_day_outbound else "14:00",
                    "earliest_return_departure": "16:00",
                    "latest_home_arrival": "23:59",
                }
                with st.spinner("TAGO에서 실제 운행정보를 조회하고 있어요..."):
                    result = search_round_trip_transport(
                        st.session_state["active_city_transport_index"],
                        req["origin_city"],
                        catalogs["destination"]["city"],
                        req["departure_date"],
                        req["return_date"],
                        int(req["travelers"]),
                        secrets=st.secrets,
                        policy=policy,
                        max_route_pairs=6,
                    )
                st.session_state["round_trip_transport_result"] = result
                stats = result.get("stats", {})
                st.success(
                    f"조회 완료 · 가는 편 {len(result['outbound'])}개 · "
                    f"돌아오는 편 {len(result['inbound'])}개 · "
                    f"API 호출 {stats.get('api_calls', result.get('api_route_calls', 0))}회 · "
                    f"캐시 적중 {stats.get('cache_hits', 0)}회"
                )
            except Exception as exc:
                st.error(f"교통편 검색 실패: {type(exc).__name__}: {exc}")

        transport_result = st.session_state.get("round_trip_transport_result")
        if transport_result and transport_result.get("destination_city") == catalogs["destination"]["city"]:
            reference = transport_result.get("reference", {})
            reference_rows = reference.get("outbound", []) + reference.get("inbound", [])
            if reference_rows:
                with st.expander("참고 운임 (실제 여행 날짜의 운행정보가 아님)"):
                    st.warning("아래 정보는 오늘 날짜 기준 참고 운임입니다. 실제 여행 날짜에 운행하는 편이 아니므로 장바구니에 추가할 수 없습니다.")
                    st.dataframe([
                        {"방향": "가는 편" if x.get("direction")=="outbound" else "귀가 편", "출발": x.get("departure"), "도착": x.get("arrival"), "참고 출발시각": x.get("departure_time"), "참고 도착시각": x.get("arrival_time"), "1인 운임": x.get("price"), "참고 날짜": x.get("reference_date")}
                        for x in reference_rows
                    ], use_container_width=True, hide_index=True)
            if transport_result.get("errors"):
                with st.expander(f"TAGO API 요청 오류 {len(transport_result['errors'])}건 확인"):
                    st.dataframe(transport_result["errors"], use_container_width=True, hide_index=True)
            for direction, label in [("outbound", "가는 편"), ("inbound", "돌아오는 편")]:
                options = transport_result.get(direction, [])
                st.markdown(f"### {label}")
                if not options:
                    st.info(f"{label} 실제 운행정보가 없어요. 날짜, 출발 도시, API Key 또는 해당 노선의 운행 여부를 확인해 주세요.")
                    continue
                labels = [
                    f"{x['departure_time'][11:16]} {x['departure']} → {x['arrival']} "
                    f"({x['type']} · {x['grade']}) · {x['duration_min']}분 · "
                    f"1인 {x['price']:,}원 / 총 {x['total_price']:,}원"
                    for x in options
                ]
                selected_index = st.selectbox(
                    f"{label} 운행편", range(len(options)),
                    format_func=lambda i, labels=labels: labels[i],
                    key=f"selected_transport_{direction}",
                )
                selected_option = options[selected_index]
                st.caption(f"예약 안내: {selected_option['booking_url']} · 운임 출처: {selected_option['price_source']}")
                if st.button(f"{label} 선택하기", key=f"add_transport_{direction}"):
                    add_or_update_cart_item(
                        st.session_state["travel_cart"],
                        f"{selected_option['departure']} → {selected_option['arrival']} ({selected_option['type']}, {selected_option['grade']})",
                        "transport", int(selected_option["price"]),
                        quantity=int(req["travelers"]),
                        source="TAGO 실제 요청 날짜 조회 운임",
                        is_estimate=False,
                        metadata=selected_option,
                        slot=direction,
                    )
                    st.success(f"{label}을 장바구니에 반영했어요. 총 {selected_option['total_price']:,}원")
                    st.rerun()
            if transport_result.get("errors"):
                with st.expander("일부 노선 조회 오류 확인"):
                    st.dataframe(transport_result["errors"], use_container_width=True, hide_index=True)


    with tab_rag:
        st.subheader("✨ AI 취향 기반 관광지 추천")
        st.write("가고 싶은 여행의 분위기나 활동을 자연어로 적어 주세요.")
        preference = st.text_area(
            "여행 취향",
            placeholder="예: 바다를 보며 조용히 산책하고 사진 찍기 좋은 곳, 사람이 너무 붐비지 않는 곳",
            key="rag_user_preference",
        )
        rag_top_k = st.slider("검색할 후보 수", min_value=3, max_value=12, value=8, key="rag_top_k")
        if st.button("내 취향에 맞는 관광지 찾기", key="run_rag_recommendation"):
            if not preference.strip():
                st.warning("여행 취향을 먼저 입력해 주세요.")
            else:
                try:
                    with st.spinner("의미 기반 검색과 AI 재평가를 진행하고 있어요..."):
                        collection = open_tour_collection(data_dir)
                        candidates = search_tour_places(
                            collection, preference, top_k=rag_top_k,
                            city=catalogs["destination"].get("city"),
                        )
                        if not candidates:
                            candidates = search_tour_places(
                                collection, preference, top_k=rag_top_k
                            )
                        ranked = rerank_tour_places(preference, candidates, top_k=5)
                    st.session_state["rag_recommendations"] = ranked
                    st.session_state["rag_recommendation_destination"] = st.session_state["active_destination_id"]
                except Exception as exc:
                    st.error(f"AI 추천 실패: {type(exc).__name__}: {exc}")
        ranked = st.session_state.get("rag_recommendations", [])
        if ranked and st.session_state.get("rag_recommendation_destination") == st.session_state.get("active_destination_id"):
            for index, item in enumerate(ranked, start=1):
                with st.container(border=True):
                    st.markdown(f"**{index}. {item['name']}**")
                    st.caption(f"의미 유사도 {item['similarity']:.3f} · AI 추천도 {item['llm_score']}/100")
                    st.write(item["recommendation_reason"])
                    match = next((p for p in catalogs["attractions"] if str(p["id"]) == str(item["id"])), None)
                    if match and st.button("추천 관광지 장바구니 담기", key=f"rag_add_{item['id']}"):
                        add_or_update_cart_item(
                            st.session_state["travel_cart"], match["name"], "attraction", 0,
                            quantity=1, source="RAG + LLM reranking",
                            is_estimate=True,
                            metadata={"contentid": match["id"], "recommendation_reason": item["recommendation_reason"],
                                      "price_status": "입장료 미확보"},
                            slot=f"attraction_{match['id']}",
                        )
                        st.success("추천 관광지를 장바구니에 담았어요.")
        elif st.session_state.get("rag_recommendation_destination") == st.session_state.get("active_destination_id"):
            st.info("아직 AI 추천 결과가 없습니다.")

    with tab_route:
        st.subheader("🗺️ 관광지 방문 순서 최적화")
        eligible_places = [
            p for p in catalogs["attractions"]
            if p.get("has_coordinates") and p.get("latitude") is not None
            and p.get("longitude") is not None
        ]
        if not eligible_places:
            st.warning("좌표가 확보된 관광지가 없습니다.")
        else:
            cart = st.session_state.get("travel_cart", {"items": []})
            cart_attraction_ids = {
                str(item.get("metadata", {}).get("contentid"))
                for item in cart.get("items", [])
                if item.get("category") == "attraction"
            }
            default_route_names = [
                p["name"] for p in eligible_places
                if str(p["id"]) in cart_attraction_ids
            ][:6]
            # Refresh default selections when the cart attraction IDs change.
            import hashlib
            cart_signature = hashlib.sha1(
                "|".join(sorted(cart_attraction_ids)).encode("utf-8")
            ).hexdigest()[:10]
            route_widget_key = "route_selected_names_{}_{}".format(
                st.session_state["active_destination_id"], cart_signature
            )
            selected_names = st.multiselect(
                "방문할 관광지 (2~6곳)",
                options=[p["name"] for p in eligible_places],
                default=default_route_names,
                max_selections=6,
                key=route_widget_key,
                help="관광지 탭에서 장바구니에 담은 관광지가 자동 선택됩니다. 이 목록에서 직접 추가·변경할 수도 있습니다.",
            )
            selected_places = [p for p in eligible_places if p["name"] in selected_names]
            start_name = None
            if len(selected_places) >= 2:
                start_widget_key = "route_start_name_{}_{}".format(
                    st.session_state["active_destination_id"], cart_signature
                )
                previous_start = st.session_state.get(start_widget_key)
                start_default = selected_names.index(previous_start) if previous_start in selected_names else 0
                start_name = st.selectbox(
                    "출발 관광지",
                    options=selected_names,
                    index=start_default,
                    key=start_widget_key,
                )
                web_key = get_secret("ODSAY_WEB_KEY")
                if not web_key:
                    st.error("ODsay Web Key가 Streamlit Secrets에 등록되어 있지 않습니다.")
                else:
                    request_id = "|".join(sorted(str(p["id"]) for p in selected_places)) + "|" + start_name
                    st.caption("ODsay Web Key로 브라우저에서 경로를 조회합니다. 가까운 관광지는 도보 추정 간선으로 연결합니다.")
                    result_from_browser = odsay_web_route_component(
                        api_key=web_key,
                        vertices=[{"id": str(p["id"]), "name": p["name"], "latitude": p["latitude"], "longitude": p["longitude"]} for p in selected_places],
                        request_id=request_id,
                        key="odsay_web_" + str(st.session_state["active_destination_id"]),
                    )
                    if result_from_browser and result_from_browser.get("request_id") == request_id:
                        if result_from_browser.get("ok"):
                            graph = result_from_browser["graph"]
                            start_place = next(p for p in selected_places if p["name"] == start_name)
                            normalized_vertices = [{**p, "id": str(p["id"])} for p in selected_places]
                            result = optimize_visit_order(graph, normalized_vertices, str(start_place["id"]))
                            itinerary = build_itinerary(result, graph, normalized_vertices, travelers=int(req["travelers"])) if result.get("success") else None
                            st.session_state["route_result"] = {
                                "graph": graph,
                                "errors": result_from_browser.get("errors", []),
                                "result": result,
                                "itinerary": itinerary,
                                "vertices": normalized_vertices,
                                "request_id": request_id,
                            }
                            st.session_state["route_destination"] = st.session_state["active_destination_id"]
                        else:
                            st.error("ODsay Web API 호출 실패: " + result_from_browser.get("error", "알 수 없는 오류"))
            else:
                st.info("경로 최적화를 위해 관광지를 2곳 이상 선택해 주세요.")
            route_result = st.session_state.get("route_result")
            current_request_id = (
                "|".join(sorted(str(p["id"]) for p in selected_places)) + "|" + start_name
                if len(selected_places) >= 2 else None
            )
            route_is_current = bool(
                route_result
                and st.session_state.get("route_destination") == st.session_state.get("active_destination_id")
                and route_result.get("request_id") == current_request_id
            )
            if route_result and not route_is_current:
                st.info("관광지 선택이 변경되었어요. 최신 선택으로 경로를 다시 조회해 주세요.")
            if route_is_current:
                result = route_result["result"]
                if result["success"]:
                    st.success(f"추천 방문 순서 · 총 이동시간 {result['total_duration_min']}분")
                    vertex_index = {str(p["id"]): p for p in route_result.get("vertices", [])}
                    for order, place_id in enumerate(result["route"], start=1):
                        place = vertex_index.get(str(place_id))
                        if place:
                            st.write(f"{order}. {place['name']}")
                    itinerary = route_result.get("itinerary")
                    if itinerary:
                        st.dataframe(itinerary["itinerary"], use_container_width=True, hide_index=True)
                        if itinerary["fare_complete"] and itinerary["total_fare"] is not None:
                            st.metric("현지 교통비 합계", f"{itinerary['total_fare']:,}원")
                        else:
                            st.info("일부 구간의 운임이 확인되지 않아 현지 교통비 합계는 표시하지 않습니다.")
                    if itinerary:
                        priced_legs = [
                            (a, b, route_result["graph"].get(str(a), {}).get(str(b), {}))
                            for a, b in zip(result["route"], result["route"][1:])
                        ]
                        priced_legs = [(a, b, edge) for a, b, edge in priced_legs if edge.get("price") is not None and int(edge.get("price") or 0) > 0]
                        if priced_legs:
                            if st.button("현지 교통비를 장바구니에 반영", key="sync_route_fares_to_cart"):
                                for a, b, edge in priced_legs:
                                    start_place = vertex_index.get(str(a), {})
                                    end_place = vertex_index.get(str(b), {})
                                    fare_per_person = int(edge["price"])
                                    add_or_update_cart_item(
                                        st.session_state["travel_cart"],
                                        f"현지 이동: {start_place.get('name', a)} → {end_place.get('name', b)}",
                                        "transport", fare_per_person,
                                        quantity=int(req["travelers"]),
                                        source="ODsay 조회 운임",
                                        is_estimate=bool(edge.get("estimated", False)),
                                        metadata={"from_id": str(a), "to_id": str(b), "duration_min": edge.get("duration_min"), "source": edge.get("source"), "fare_per_person": fare_per_person},
                                        slot=f"local_route_{a}_{b}",
                                    )
                                st.success("확인된 현지 교통비를 인원수에 맞춰 장바구니에 반영했어요.")
                                st.rerun()
                        else:
                            st.info("장바구니에 추가할 유료 대중교통 운임이 없습니다. 도보 구간이나 운임 미확보 구간은 제외됩니다.")
                else:
                    st.warning(result["message"])
                if route_result.get("errors"):
                    with st.expander("경로 조회 오류 및 도보 대체 확인"):
                        st.dataframe(route_result["errors"], use_container_width=True, hide_index=True)

    with tab_itinerary:
        st.subheader("🗓️ 최종 여행 일정표")
        st.caption("선택한 교통편, 최적 방문 순서, 장바구니 항목을 모아 일정 초안을 만듭니다. 확인되지 않은 영업시간이나 예약 시각은 임의로 만들지 않습니다.")
        cart = st.session_state.get("travel_cart", {"items": []})
        route_result = st.session_state.get("route_result")
        route_is_current = bool(
            route_result
            and st.session_state.get("route_destination") == st.session_state.get("active_destination_id")
            and route_result.get("result", {}).get("success")
        )
        if not route_is_current:
            st.info("먼저 경로 최적화 탭에서 관광지 2곳 이상을 선택하고 방문 순서를 계산해 주세요.")
        else:
            if st.button("최종 일정표 만들기", type="primary", key="build_final_trip_itinerary"):
                route_ids = [str(x) for x in route_result["result"]["route"]]
                route_places = {str(p["id"]): p for p in catalogs["attractions"]}
                if any(pid not in route_places for pid in route_ids):
                    st.error("일부 관광지 정보를 찾지 못해 일정표를 만들 수 없습니다.")
                else:
                    start_day = date.fromisoformat(req["departure_date"])
                    end_day = date.fromisoformat(req["return_date"])
                    day_count = max(1, (end_day - start_day).days + 1)
                    items = cart.get("items", [])
                    outbound = next((x for x in items if x.get("slot") == "outbound"), None)
                    inbound = next((x for x in items if x.get("slot") == "inbound"), None)
                    meals = [x for x in items if x.get("category") == "food"]
                    stays = [x for x in items if x.get("category") == "accommodation"]
                    schedule = []
                    def add_schedule(day_no, category, title, detail, price, note=""):
                        schedule.append({
                            "날짜": (start_day.fromordinal(start_day.toordinal() + day_no - 1)).isoformat(),
                            "일차": f"{day_no}일 차",
                            "구분": category,
                            "일정": title,
                            "상세": detail,
                            "예산 반영액": int(price or 0),
                            "참고": note,
                        })
                    if outbound:
                        meta = outbound.get("metadata", {})
                        add_schedule(1, "이동", outbound["name"],
                                     f"{meta.get('departure_time','')} 출발 · {meta.get('arrival_time','')} 도착",
                                     outbound["total_price"], "선택한 TAGO 운행정보")
                    for idx, pid in enumerate(route_ids):
                        day_no = min(day_count, (idx * day_count // len(route_ids)) + 1)
                        place = route_places[pid]
                        add_schedule(day_no, "관광", place["name"],
                                     f"{place.get('category','관광지')} · {place.get('address','주소 정보 없음')}",
                                     0, "입장료 미확보 · Graph 최적 방문 순서")
                    for idx, meal in enumerate(meals):
                        day_no = min(day_count, idx + 1)
                        add_schedule(day_no, "식사", meal["name"],
                                     f"수량 {meal['quantity']} · {meal.get('source','가격 정보')}",
                                     meal["total_price"], "식사 시각은 사용자가 조정")
                    for stay in stays:
                        add_schedule(1, "숙박", stay["name"],
                                     f"객실: {stay.get('metadata',{}).get('room_name','선택 객실')}",
                                     stay["total_price"], "체크인·체크아웃 시각 확인 필요")
                    if inbound:
                        meta = inbound.get("metadata", {})
                        add_schedule(day_count, "귀가", inbound["name"],
                                     f"{meta.get('departure_time','')} 출발 · {meta.get('arrival_time','')} 도착",
                                     inbound["total_price"], "선택한 TAGO 운행정보")
                    st.session_state["final_trip_schedule"] = schedule
                    st.session_state["final_trip_schedule_destination"] = st.session_state["active_destination_id"]
            schedule = st.session_state.get("final_trip_schedule", [])
            if schedule and st.session_state.get("final_trip_schedule_destination") == st.session_state.get("active_destination_id"):
                st.success("여행 일정 초안이 생성됐어요.")
                st.dataframe(schedule, use_container_width=True, hide_index=True)
                summary = calculate_cart_budget(cart)
                e1, e2, e3 = st.columns(3)
                e1.metric("총예산", f"{summary['budget']:,}원")
                e2.metric("장바구니 반영액", f"{summary['total_cost']:,}원")
                e3.metric("남은 예산", f"{summary['remaining_budget']:,}원")
                st.caption("가격 미확보 관광지와 미확보 현지 이동비는 합계에서 제외됩니다. 일정의 날짜 배치는 초안이며 영업시간과 예약 가능 여부는 별도 확인이 필요합니다.")
                import csv
                from io import StringIO
                output = StringIO()
                writer = csv.DictWriter(output, fieldnames=list(schedule[0].keys()))
                writer.writeheader()
                writer.writerows(schedule)
                st.download_button("일정표 CSV 다운로드", output.getvalue().encode("utf-8-sig"),
                                   file_name="ddeonaja_trip_itinerary.csv", mime="text/csv")
            else:
                st.info("최종 일정표 만들기 버튼을 눌러 일정 초안을 생성하세요.")

    with tab_attractions:
        st.subheader("관광지 탐색")
        f1, f2, f3 = st.columns(3)
        with f1:
            attraction_keyword = st.text_input("관광지 이름")
            attraction_category = st.selectbox("관광 유형", ["전체", "관광지", "문화시설", "축제·행사", "여행코스", "레포츠"])
        with f2:
            attraction_priority = st.selectbox("추천 우선순위", ["전체", "대표 추천", "추천 관광지", "일반 관광지"])
            attraction_mood = st.selectbox("여행 감성", ["전체", "바다", "자연·힐링", "역사·문화", "사진·감성", "체험·액티비티", "일반 관광"])
        with f3:
            image_only = st.checkbox("사진이 있는 관광지만")
            overview_only = st.checkbox("소개문이 있는 관광지만")
        found = filter_attractions(
            catalogs["attractions"], attraction_keyword or None,
            attraction_category, attraction_priority, attraction_mood,
            image_only, overview_only,
        )
        st.caption(f"검색 결과 {len(found)}곳")
        cart = st.session_state.get("travel_cart")
        for place in found[:30]:
            with st.container(border=True):
                left, right = st.columns([1, 2])
                with left:
                    if place.get("image_url"):
                        st.image(place["image_url"], use_container_width=True)
                    else:
                        st.caption("사진 정보 없음")
                with right:
                    st.markdown(f"**{place['name']}** · {place['priority_label']}")
                    st.caption(f"{place['category']} · {place['address']}")
                    st.write(place.get("overview") or "공식 소개문이 확보되지 않았습니다.")
                    st.caption("입장료 정보는 확보되지 않아 현재 예산에는 포함하지 않습니다.")
                    if st.button("관광지 장바구니 담기", key=f"add_attraction_{place['id']}"):
                        add_or_update_cart_item(
                            cart, place["name"], "attraction", 0, quantity=1,
                            source=place.get("source", "TourAPI"),
                            is_estimate=True,
                            metadata={"contentid": place["id"], "address": place.get("address"),
                                      "image_url": place.get("image_url"), "price_status": "입장료 미확보"},
                            slot=f"attraction_{place['id']}",
                        )
                        st.success(f"{place['name']}을(를) 담았어요.")

    with tab_food:
        st.subheader("음식점 메뉴 탐색")
        q1, q2, q3 = st.columns(3)
        with q1:
            restaurant_keyword = st.text_input("음식점 이름", key="restaurant_keyword")
            menu_keyword = st.text_input("메뉴 이름", key="menu_keyword")
        with q2:
            cuisine = st.selectbox("음식 유형", ["전체", "한식", "중식", "일식", "양식", "기타요식업"])
            min_price = st.number_input("최소 가격", min_value=0, value=0, step=1000)
        with q3:
            max_price = st.number_input("최대 가격", min_value=0, value=50000, step=1000)
        foods = filter_food_catalog(
            catalogs["food"], restaurant_keyword or None,
            menu_keyword or None, cuisine, min_price, max_price,
        )
        st.caption(f"검색 결과 {len(foods)}개 메뉴")
        cart = st.session_state.get("travel_cart")
        for food in foods[:50]:
            with st.container(border=True):
                left, right = st.columns([4, 1])
                with left:
                    st.markdown(f"**{food['restaurant_name']}** · {food['menu_name']}")
                    st.caption(f"{food['cuisine_type']} · {food['address']}")
                    st.write(f"1인 {food['price']:,}원 · {req['travelers']}명 기준 {food['price'] * req['travelers']:,}원")
                with right:
                    if st.button("담기", key=f"add_food_{food['id']}"):
                        add_or_update_cart_item(
                            cart, f"{food['restaurant_name']} - {food['menu_name']}",
                            "food", food["price"], quantity=req["travelers"],
                            source=food.get("price_source", "등록 가격"),
                            is_estimate=food.get("is_estimate", False),
                            metadata=food, slot=f"food_{food['id']}",
                        )
                        st.success("음식 메뉴를 장바구니에 담았어요.")

        st.divider()
        st.subheader("🍽️ 예산에 맞는 메뉴 조합 추천")
        st.caption("선택하지 않은 메뉴 중에서 예산 안에 들어오는 조합을 0/1 Knapsack으로 탐색합니다. 추천 점수는 음식 유형별 선호도 입력을 사용합니다.")

        cart = st.session_state.get("travel_cart")
        already_selected_ids = {
            item.get("metadata", {}).get("id")
            for item in cart["items"]
            if item.get("category") == "food"
        }
        food_budget = st.number_input(
            "식비 추천 예산 (전체 인원 기준, 원)",
            min_value=0,
            max_value=max(0, int(req["budget"])),
            value=min(50000 * int(req["travelers"]), int(req["budget"])),
            step=5000,
            key="food_knapsack_budget",
        )
        score_cols = st.columns(5)
        cuisine_scores = {}
        for col, cuisine_name in zip(
            score_cols, ["한식", "중식", "일식", "양식", "기타요식업"]
        ):
            with col:
                cuisine_scores[cuisine_name] = st.slider(
                    cuisine_name, min_value=1, max_value=5, value=3,
                    key=f"food_score_{cuisine_name}",
                )

        if st.button("식비 최적 조합 추천받기", key="run_food_knapsack"):
            candidates = build_food_knapsack_candidates(
                catalogs["food"], already_selected_ids,
                cuisine_scores, int(req["travelers"]),
            )
            result = solve_01_knapsack(candidates, int(food_budget))
            st.session_state["food_knapsack_result"] = result
            st.session_state["food_knapsack_destination"] = st.session_state.get("active_destination_id")
            st.success(
                f"추천 조합을 찾았어요: {len(result['selected_items'])}개 메뉴 · "
                f"총 {result['total_cost']:,}원 · 잔여 식비 {result['remaining_budget']:,}원"
            )

        result = st.session_state.get("food_knapsack_result")
        if result and st.session_state.get("food_knapsack_destination") == st.session_state.get("active_destination_id"):
            st.markdown("**추천 메뉴 조합**")
            for recommended in result["selected_items"]:
                st.write(
                    f"- {recommended['restaurant_name']} · {recommended['name']} "
                    f"({recommended['unit_price']:,}원/인, 전체 {recommended['weight']:,}원)"
                )
            if st.button("추천 메뉴를 장바구니에 담기", key="add_knapsack_recommendations"):
                for recommended in result["selected_items"]:
                    food = recommended["metadata"]
                    add_or_update_cart_item(
                        cart,
                        f"{food['restaurant_name']} - {food['menu_name']}",
                        "food",
                        food["price"],
                        quantity=int(req["travelers"]),
                        source=food.get("price_source", "등록 가격"),
                        is_estimate=food.get("is_estimate", False),
                        metadata=food,
                        slot=f"food_{food['id']}",
                    )
                st.success("추천 메뉴를 장바구니에 반영했어요.")
                st.rerun()

    with tab_stays:
        st.subheader("숙박시설 및 객실 탐색")
        stay_keyword = st.text_input("숙박시설 또는 객실 이름")
        stay_max_price = st.number_input("최대 총 숙박비", min_value=0, value=500000, step=10000)
        stays = filter_accommodation_catalog(
            catalogs["accommodations"], max_price=stay_max_price,
            keyword=stay_keyword or None,
        )
        st.caption(f"검색 결과 {len(stays)}개 객실")
        cart = st.session_state.get("travel_cart")
        for stay in stays[:50]:
            with st.container(border=True):
                st.markdown(f"**{stay['name']}** · {stay['room_name']}")
                st.caption(f"{stay['nights']}박 · 필요 객실 {stay['room_count']}개 · {stay['base_count']}인 기준 객실")
                st.write(f"총 숙박비 {stay['price']:,}원 · 1인 부담액 약 {round(stay['total_price_per_person']):,}원")
                if st.button("숙박 장바구니 담기", key=f"add_stay_{stay['id']}"):
                    add_or_update_cart_item(
                        cart, f"{stay['name']} - {stay['room_name']}",
                        "accommodation", stay["price"], quantity=1,
                        source=stay.get("price_source", "객실 가격 데이터"),
                        is_estimate=True, metadata=stay,
                        slot="selected_accommodation",
                    )
                    st.success("숙박시설을 장바구니에 담았어요.")

st.divider()
st.markdown('<p class="caption-soft">떠나자 · 문득 삶이 낯설어질 땐, 떠나자.</p>', unsafe_allow_html=True)


# Persistent per-session travel cart summary
if "travel_cart" in st.session_state:
    cart = st.session_state["travel_cart"]
    summary = calculate_cart_budget(cart)
    st.divider()
    st.header("🧳 나의 여행 장바구니")
    m1, m2, m3 = st.columns(3)
    m1.metric("총예산", f"{summary['budget']:,}원")
    m2.metric("현재 선택 금액", f"{summary['total_cost']:,}원")
    m3.metric("남은 예산", f"{summary['remaining_budget']:,}원")
    st.progress(min(summary["usage_rate"] / 100, 1.0))
    st.caption(f"예산 사용률 {summary['usage_rate']}% · 선택 항목 {summary['item_count']}개")
    if cart["items"]:
        for item in list(cart["items"]):
            row1, row2 = st.columns([5, 1])
            with row1:
                price_note = " (가격 미확보)" if item["category"] == "attraction" else ""
                st.write(f"**{item['name']}**{price_note} · {item['total_price']:,}원")
                st.caption(f"{item['category']} · 수량 {item['quantity']}")
            with row2:
                if st.button("삭제", key=f"remove_{item['item_id']}"):
                    remove_cart_item(cart, item["item_id"])
                    st.rerun()
    else:
        st.info("아직 선택한 항목이 없습니다. 관광지·음식점·숙박 탭에서 '담기'를 눌러보세요.")
    if not summary["within_budget"]:
        st.warning(f"예산을 {summary['exceeded_amount']:,}원 초과했어요.")
