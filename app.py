from __future__ import annotations

from datetime import date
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
.stApp { background: #FFFFFF; color: #25252B; }
.block-container { max-width: 1180px; padding-top: 2rem; }
.hero {
    background: linear-gradient(110deg, #FCE7F3 0%, #F3E8FF 35%, #E0F2FE 68%, #DCFCE7 100%);
    color: #242431; padding: 2.2rem 2.5rem; border-radius: 24px;
    margin-bottom: 1.5rem; border: 1px solid #F1EAF5;
}
.hero h1 { color: #242431; font-size: 2.45rem; margin: .3rem 0; }
.hero p { color: #555568; margin: .5rem 0 0; font-size: 1.02rem; }
div[data-testid="stMetric"] {
    background: #FFFFFF; border: 1px solid #ECECF2;
    padding: 1rem; border-radius: 15px;
}
div.stButton > button[kind="primary"] {
    border: 0; background: linear-gradient(90deg,#F9A8D4,#C4B5FD,#93C5FD,#86EFAC);
    color: #25252B; font-weight: 700;
}
.caption-soft { color: #777789; font-size: .9rem; }
</style>
<div class="hero">
  <div style="font-size:.82rem;letter-spacing:.16em;">DDEO-NAJA TRAVEL AGENT</div>
  <h1>문득 삶이 낯설어질 땐, 떠나자. 🌈</h1>
  <p>여행을 꿈꾸는 순간부터 실제 계획까지, 나만의 국내 여행을 설계해 보세요.</p>
</div>
""", unsafe_allow_html=True)

st.subheader("어디로 떠나볼까요?")
st.write("여행 지역과 예산, 취향을 입력하면 떠나자가 여행 계획을 함께 구성합니다.")

# Prefer the ZIP committed under data/. Restore it after each fresh Streamlit runtime.
@st.cache_resource(show_spinner="떠나자 여행 데이터를 준비하고 있어요...")
def _load_bundled_data_once():
    archive = Path(__file__).resolve().parent / "data" / "travel_agent_final_20261213_014604.zip"
    return restore_bundled_travel_data(archive)

bundled_data = _load_bundled_data_once()
if bundled_data.get("available"):
    default_data_dir = Path(bundled_data["data_dir"])
else:
    default_data_dir = get_data_dir()

# Manual upload remains as a fallback for local development only.
data_dir = Path(st.session_state.get("ddeo_data_dir", default_data_dir))
inventory = data_inventory(data_dir)
with st.expander("여행 데이터 연결", expanded=not inventory["available"]):
    if inventory["available"] and validate_data_directory(data_dir)["valid"]:
        st.success(f"데이터 디렉터리 확인: {inventory['file_count']}개 파일")
        st.caption(inventory["path"])
        report = validate_data_directory(data_dir)
        if report["valid"]:
            st.success(f"필수 데이터 검증 완료 · 지역 데이터 {report['region_file_count']}개 · ChromaDB 파일 {report['chroma_file_count']}개")
            if report["missing_region_data"]:
                st.warning("지역 관광 데이터가 없는 지역 코드: " + ", ".join(report["missing_region_data"]))
        else:
            st.error("데이터 검증이 완료되지 않았습니다. 누락 파일: " + ", ".join(report["missing_files"]))
    else:
        st.info("Colab Cell 231에서 만든 최종 ZIP을 업로드하면 이 실행 환경에서 데이터를 확인할 수 있습니다.")
    if not (inventory["available"] and validate_data_directory(data_dir)["valid"]):
        uploaded_zip = st.file_uploader("최종 여행 데이터 ZIP 업로드", type=["zip"], key="travel_data_zip")
        if uploaded_zip and st.button("데이터 복원 및 검증", key="restore_travel_data"):
            try:
                temp_zip = Path("/tmp/ddeo_naja_upload.zip")
                temp_zip.write_bytes(uploaded_zip.getvalue())
                target_dir = Path("/tmp/ddeo_naja_travel_data")
                extract_travel_data_archive(temp_zip, target_dir, overwrite=True)
                report = validate_data_directory(target_dir)
                if not report["valid"]:
                    st.error(f"데이터 검증 실패: {report}")
                else:
                    st.session_state["ddeo_data_dir"] = str(target_dir)
                    st.success(f"복원 완료: {report['core_file_count']}/{report['core_file_total']} 필수 파일, 지역 데이터 {report['region_file_count']}개")
                    if report["missing_region_data"]:
                        st.warning("일부 지역의 관광 데이터가 ZIP에 없습니다: " + ", ".join(report["missing_region_data"]))
                    st.rerun()
            except Exception as exc:
                st.error(f"복원 실패: {type(exc).__name__}: {exc}")

with st.container(border=True):
    c1, c2, c3 = st.columns(3)
    with c1:
        destination_label = st.selectbox(
            "여행 지역",
            ["강릉", "속초", "춘천", "전주", "경주", "여수", "군산", "통영"],
        )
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
        end_date = st.date_input("귀가일", value=date.today())

    interests = st.multiselect(
        "여행 취향",
        ["바다", "자연·힐링", "역사·문화", "맛집 탐방", "사진·감성", "체험·액티비티", "도시 여행", "조용한 휴식"],
        default=["자연·힐링", "맛집 탐방"],
    )

    if st.button("여행 계획 시작하기", type="primary", use_container_width=True):
        if end_date <= start_date:
            st.error("귀가일은 출발일보다 뒤여야 합니다.")
        else:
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

    tab_transport, tab_attractions, tab_food, tab_stays, tab_rag, tab_route = st.tabs(["왕복 교통편", "관광지", "음식점·메뉴", "숙박", "AI 취향 추천", "경로 최적화"])


    with tab_transport:
        st.subheader("왕복 교통편 선택")
        st.caption(f"{req['origin_city']} 출발 · {catalogs['destination']['city']} 도착 · {req['travelers']}명")
        st.write("선택한 날짜의 TAGO 실제 운행정보를 조회합니다. 가는 편과 돌아오는 편은 각각 선택할 수 있습니다.")
        if st.button("왕복 교통편 검색", key="search_round_trip_transport"):
            try:
                policy = {
                    "earliest_departure": "06:00",
                    "latest_destination_arrival": "14:00",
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
                    )
                st.session_state["round_trip_transport_result"] = result
                st.success(
                    f"조회 완료 · 가는 편 {len(result['outbound'])}개 · "
                    f"돌아오는 편 {len(result['inbound'])}개 · "
                    f"노선 조회 {result['api_route_calls']}회"
                )
            except Exception as exc:
                st.error(f"교통편 검색 실패: {type(exc).__name__}: {exc}")

        transport_result = st.session_state.get("round_trip_transport_result")
        if transport_result and transport_result.get("destination_city") == catalogs["destination"]["city"]:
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
            selected_names = st.multiselect(
                "방문할 관광지 (2~6곳)",
                options=[p["name"] for p in eligible_places],
                default=[],
                max_selections=6,
                key="route_selected_names",
                help="선택한 관광지를 모두 방문하는 순서를 이동시간 기준으로 탐색합니다.",
            )
            selected_places = [p for p in eligible_places if p["name"] in selected_names]
            if len(selected_places) >= 2:
                start_name = st.selectbox(
                    "출발 관광지",
                    options=selected_names,
                    key="route_start_name",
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
                            st.session_state["route_result"] = {"graph": graph, "errors": result_from_browser.get("errors", []), "result": result, "itinerary": itinerary}
                            st.session_state["route_destination"] = st.session_state["active_destination_id"]
                        else:
                            st.error("ODsay Web API 호출 실패: " + result_from_browser.get("error", "알 수 없는 오류"))
            else:
                st.info("경로 최적화를 위해 관광지를 2곳 이상 선택해 주세요.")
            route_result = st.session_state.get("route_result")
            if route_result and st.session_state.get("route_destination") == st.session_state.get("active_destination_id"):
                result = route_result["result"]
                if result["success"]:
                    st.success(f"추천 방문 순서 · 총 이동시간 {result['total_duration_min']}분")
                    vertex_index = {p["id"]: p for p in selected_places}
                    for order, place_id in enumerate(result["route"], start=1):
                        place = vertex_index[place_id]
                        st.write(f"{order}. {place['name']}")
                    itinerary = route_result.get("itinerary")
                    if itinerary:
                        st.dataframe(itinerary["itinerary"], use_container_width=True, hide_index=True)
                        if itinerary["fare_complete"] and itinerary["total_fare"] is not None:
                            st.metric("현지 교통비 합계", f"{itinerary['total_fare']:,}원")
                        else:
                            st.info("일부 구간의 운임이 확인되지 않아 현지 교통비 합계는 표시하지 않습니다.")
                else:
                    st.warning(result["message"])
                if route_result.get("errors"):
                    with st.expander("경로 조회 오류 및 도보 대체 확인"):
                        st.dataframe(route_result["errors"], use_container_width=True, hide_index=True)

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
