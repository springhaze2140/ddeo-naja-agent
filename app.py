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
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] { background: #FFF9E9 !important; color: #292633; font-family: 'Nunito','Jua',sans-serif; }
[data-testid="stHeader"] { background: rgba(255,249,233,.92) !important; }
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

# A separate loading screen runs before the results page.
if st.session_state.get("discovery_page") == "loading":
    st.markdown("""
    <style>
    .loading-wrap { min-height:70vh; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; }
    .loading-title { font-family:'Jua',sans-serif; font-size:2.2rem; color:#393342; margin-bottom:1.5rem; }
    .loading-rainbow { font-family:'Jua',sans-serif; background:linear-gradient(100deg,#F28DBD,#B49AE8,#82B9EC,#75CFA8); -webkit-background-clip:text; background-clip:text; color:transparent; }
    .loading-dots { font-size:2.8rem; letter-spacing:.45rem; animation:loadingPulse 1.2s ease-in-out infinite; }
    @keyframes loadingPulse { 0%,100% { opacity:.35; transform:translateY(0); } 50% { opacity:1; transform:translateY(-5px); } }
    </style>
    <div class="loading-wrap"><div class="loading-title"><span class="loading-rainbow">떠나자</span></div><div class="loading-dots">🌈 ✦ 🌈</div></div>
    """, unsafe_allow_html=True)
    try:
        with st.spinner("여행지를 찾고 있어요"):
            result = discover(data_dir, st.session_state["discovery_request"], meal_count=st.session_state["trip_request"]["meal_count"])
            st.session_state["discovery_result"] = result
            try:
                st.session_state["discovery_explanation"] = generate_recommendation_explanation(result)
            except Exception:
                st.session_state["discovery_explanation"] = None
        st.session_state["discovery_page"] = "results"
        st.rerun()
    except Exception as exc:
        st.session_state["discovery_page"] = "form"
        st.error(f"여행지를 추천하지 못했어요: {type(exc).__name__}: {exc}")

if st.session_state.get("discovery_page") != "results":
    # STEP 1 · 여행 조건 입력
    st.markdown("""
    <style>
    .setup-page { max-width: 900px; margin: 0 auto; padding: 1.4rem .4rem 2.5rem; }
    /* Streamlit form is a separate DOM block, not nested inside the decorative setup-page HTML. */
    div[data-testid="stForm"] {
        background: #FFFFFF !important;
        background-color: #FFFFFF !important;
        border: 1px solid #EFE8D8 !important;
        border-radius: 26px !important;
        padding: 2rem 2.1rem !important;
        box-shadow: 0 12px 32px rgba(70, 55, 25, 0.12) !important;
        overflow: visible !important;
    }
    div[data-testid="stForm"] > form {
        background: #FFFFFF !important;
        background-color: #FFFFFF !important;
    }
    .setup-title { text-align:center; font-family:'Nunito',sans-serif; font-size:clamp(2.2rem,4.6vw,3.35rem); font-weight:800; letter-spacing:-.045em; color:#292633; margin:0 0 .55rem; }
    .setup-rainbow { background:linear-gradient(100deg,#F28DBD 0%,#B49AE8 34%,#82B9EC 67%,#75CFA8 100%); -webkit-background-clip:text; background-clip:text; color:transparent; }
    .setup-description { text-align:center; color:#777181; font-size:1.05rem; font-weight:600; margin:0 0 0; }
    .setup-section-title { font-family:'Nunito',sans-serif; font-size:1.35rem; font-weight:800; color:#292633; margin:1.55rem 0 .8rem; }
    .budget-label { font-family:'Nunito',sans-serif; font-size:1.55rem; font-weight:800; margin:0 0 .6rem; }
    .mood-help { color:#777181; font-size:.92rem; margin:-.35rem 0 1rem; }
    div[data-testid="stCheckbox"] { border:1.5px solid #292633; border-radius:16px; padding:.62rem .75rem; min-height:3.35rem; background:#fff; }
    div[data-testid="stCheckbox"] label { font-weight:700; }
    div[data-testid="stCheckbox"] [data-testid="stCheckbox"] { border:0; }
    /* Explicit Streamlit form-submit selectors: target the button wrapper and its text nodes. */
    div[data-testid="stFormSubmitButton"],
    div[data-testid="stFormSubmitButton"] > button,
    div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] {
        width:100% !important;
    }
    div[data-testid="stFormSubmitButton"] button,
    div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] button {
        width:100% !important;
        min-height:5rem !important;
        padding:1rem 1.4rem !important;
        border:0 !important;
        border-radius:18px !important;
        background:linear-gradient(100deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:1.8rem !important;
        font-weight:400 !important;
        box-shadow:0 9px 24px rgba(160,125,185,.28) !important;
    }
    div[data-testid="stFormSubmitButton"] button p,
    div[data-testid="stFormSubmitButton"] button span,
    div[data-testid="stFormSubmitButton"] button div,
    div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] button p,
    div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] button span {
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:1.8rem !important;
        line-height:1.2 !important;
        font-weight:400 !important;
    }
    div[data-testid="stFormSubmitButton"] button:hover {
        border:0 !important;
        filter:saturate(1.12) !important;
        transform:translateY(-1px);
    }
    </style>
    <div class="setup-page">
      <h1 class="setup-title">어디로든 <span class="setup-rainbow">떠나자</span></h1>
      <p class="setup-description">예산과 감성에 맞는 여행지를 AI가 자동으로 추천해드립니다.</p>
    </div>
    """, unsafe_allow_html=True)

    with st.container():
        st.markdown('<div class="setup-page">', unsafe_allow_html=True)
        with st.form("destination_discovery_form"):
            st.markdown('<div class="budget-label"><span class="setup-rainbow">얼마의 예산으로</span> 떠나볼까요?</div>', unsafe_allow_html=True)
            budget = st.number_input("총 예산 (원)", min_value=10000, max_value=100000000, value=300000, step=10000, format="%d", label_visibility="collapsed")
            st.markdown('<div class="setup-section-title">어떤 여행을 좋아하나요?</div><p class="mood-help">마음이 끌리는 여행 감성을 골라주세요. 여러 개 선택할 수 있어요.</p>', unsafe_allow_html=True)
            mood_options = ["바다", "자연·힐링", "역사·문화", "맛집 탐방", "사진·감성", "체험·액티비티", "도시 여행", "조용한 휴식"]
            mood_cols = st.columns(4)
            selected_moods = []
            for idx, mood in enumerate(mood_options):
                with mood_cols[idx % 4]:
                    if st.checkbox(mood, value=mood in ["자연·힐링", "맛집 탐방"], key=f"mood_choice_{idx}"):
                        selected_moods.append(mood)
            st.markdown('<div class="setup-section-title">나만의 여행 감성</div>', unsafe_allow_html=True)
            custom_preference = st.text_area("나만의 여행 감성", placeholder="예: 혼자 조용히 바다를 보며 걷고 싶어요", height=105, label_visibility="collapsed")
            st.markdown('<div class="setup-section-title">여행 기본 정보</div>', unsafe_allow_html=True)
            small1, small2 = st.columns(2)
            with small1:
                travelers = st.number_input("여행 인원", min_value=1, max_value=12, value=2, step=1)
            with small2:
                if inventory.get("available") and (data_dir / "city_transport_index.json").exists():
                    departure_cities = sorted(load_json(data_dir / "city_transport_index.json").keys())
                else:
                    departure_cities = ["서울"]
                origin_city = st.selectbox("출발 도시", departure_cities, index=departure_cities.index("서울") if "서울" in departure_cities else 0)
            date1, date2 = st.columns(2)
            with date1:
                start_date = st.date_input("출발일", value=date.today())
            with date2:
                end_date = st.date_input("귀가일", value=date.today() + timedelta(days=1))
            trip_days = max(1, (end_date - start_date).days + 1)
            default_meals = 2 if trip_days == 1 else trip_days * 3 - 2
            meal_count = st.number_input("여행 중 식사 횟수", min_value=0, max_value=trip_days * 3, value=min(default_meals, trip_days * 3), step=1)
            st.markdown('<div class="setup-submit">', unsafe_allow_html=True)
            submitted = st.form_submit_button("내 예산과 감성에 맞는 여행지 추천", use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)

    if submitted:
        if end_date < start_date:
            st.error("귀가일은 출발일보다 뒤여야 합니다.")
        else:
            request = {
                "departure_city": origin_city,
                "departure_date": start_date.isoformat(),
                "return_date": end_date.isoformat(),
                "travelers": int(travelers),
                "total_budget": int(budget),
                "selected_moods": selected_moods,
                "custom_preference": custom_preference.strip(),
            }
            st.session_state["trip_request"] = {
                "origin_city": origin_city, "travelers": int(travelers), "budget": int(budget),
                "departure_date": start_date.isoformat(), "return_date": end_date.isoformat(),
                "interests": selected_moods, "custom_preference": custom_preference.strip(),
                "meal_count": int(meal_count),
            }
            st.session_state["discovery_request"] = request
            st.session_state.pop("discovery_result", None)
            st.session_state.pop("discovery_explanation", None)
            st.session_state["discovery_page"] = "loading"
            st.rerun()


# STEP 2 · 추천 여행지 선택
if st.session_state.get("discovery_page") == "results" and st.session_state.get("discovery_result"):
    result = st.session_state["discovery_result"]
    explanation = st.session_state.get("discovery_explanation") or {}
    st.markdown("""
    <style>
    .result-title { text-align:center; font-family:'Nunito',sans-serif; font-size:clamp(2.1rem,4.5vw,3.2rem); font-weight:800; letter-spacing:-.045em; color:#292633; margin:.2rem 0 .5rem; }
    .result-rainbow { background:linear-gradient(100deg,#F28DBD,#B49AE8,#82B9EC,#75CFA8); -webkit-background-clip:text; background-clip:text; color:transparent; font-family:'Jua',sans-serif; }
    /* Force the complete Streamlit bordered container and its inner layout to be a white card. */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background:#FFFFFF !important;
        background-color:#FFFFFF !important;
        border:1.5px solid #EEE5D5 !important;
        border-radius:22px !important;
        padding:1.15rem 1.25rem !important;
        margin:.75rem 0 !important;
        box-shadow:0 8px 24px rgba(55,45,25,.12) !important;
        overflow:visible !important;
    }
    div[data-testid="stVerticalBlockBorderWrapper"] > div,
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stHorizontalBlock"],
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stColumn"],
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"],
    div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stElementContainer"] {
        background-color:transparent !important;
    }

    /* BaseWeb radio: style the visible outer circle and its inner dot. */
    div[data-testid="stRadio"] { min-height:100%; display:flex !important; align-items:center !important; justify-content:center !important; }
    div[data-testid="stRadio"] > label { display:none !important; }
    div[data-testid="stRadio"] [role="radiogroup"] { display:flex !important; align-items:center !important; justify-content:center !important; }
    div[data-testid="stRadio"] label[data-baseweb="radio"] {
        padding:.4rem !important; cursor:pointer !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-of-type {
        width:1.35rem !important; height:1.35rem !important;
        min-width:1.35rem !important; min-height:1.35rem !important;
        border:3px solid #292633 !important;
        border-radius:50% !important;
        background:#FFFFFF !important;
        box-shadow:none !important;
        transition:background .15s ease, border-color .15s ease !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-of-type > div {
        width:100% !important; height:100% !important;
        border:0 !important; border-radius:50% !important;
        background:transparent !important; box-shadow:none !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input[type="radio"]:checked) > div:first-of-type,
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input[aria-checked="true"]) > div:first-of-type {
        border:3px solid #292633 !important;
        background:linear-gradient(135deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
        box-shadow:none !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input[type="radio"]:checked) > div:first-of-type > div,
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input[aria-checked="true"]) > div:first-of-type > div {
        background:transparent !important; opacity:0 !important;
    }
    .destination-name { font-size:1.45rem; font-weight:800; color:#292633; margin:0 0 .35rem; }
    .destination-summary { font-size:1rem; color:#6E6876; line-height:1.4; margin:.1rem 0 .65rem; display:-webkit-box; -webkit-line-clamp:1; -webkit-box-orient:vertical; overflow:hidden; }
    .destination-cost { border:2px solid transparent; border-radius:15px; background:linear-gradient(#fff,#fff) padding-box,linear-gradient(100deg,#F7A8CF,#C6A8F5,#9BC8F5,#9BDDBB) border-box; padding:.7rem 1rem; font-size:1.2rem; font-weight:800; color:#292633; margin:.45rem 0; }
    .alternative-title { font-size:1.55rem; font-weight:800; color:#292633; margin:2rem 0 .8rem; }
    .small-cost { font-size:1.05rem; font-weight:700; color:#5E5867; }
    div[data-testid="stExpander"] { background:#FFFFFF; border:1px solid #F0E8D9; border-radius:14px; }
    div.st-key-continue_from_destination_results button,
    div.st-key-continue_from_destination_results button * {
        font-family:'Jua',sans-serif !important;
        font-size:1.8rem !important;
        font-weight:400 !important;
    }
    div.st-key-continue_from_destination_results button {
        width:100% !important; min-height:4.8rem !important; border:0 !important;
        border-radius:18px !important;
        background:linear-gradient(100deg,#F7A8CF,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB) !important;
        color:#292633 !important;
        box-shadow:0 9px 24px rgba(160,125,185,.25) !important;
    }
    </style>
    <h1 class="result-title">추천 여행지로 <span class="result-rainbow">떠나자</span></h1>
    """, unsafe_allow_html=True)

    registry = load_destination_registry(data_dir)
    registry_by_id = {str(x["destination_id"]): x for x in registry}
    def destination_image(destination_id):
        path = data_dir / f"{destination_id}_places.json"
        if not path.exists():
            return None
        try:
            places = load_json(path, default=[])
            return next((x.get("image_url") for x in places if x.get("image_url") and x.get("type") in {"attraction","culture","leisure"}), None)
        except Exception:
            return None
    def cost_detail(candidate, adjusted=False):
        details = candidate.get("cost_details", {})
        if adjusted:
            return
        rows = [
            ("식비", details.get("food_cost")),
            ("숙박비", details.get("stay_cost")),
            ("교통비", details.get("transport_cost")),
            ("남은 예산", candidate.get("remaining_budget")),
        ]
        for label, value in rows:
            st.write(f"**{label}** · " + (f"{int(value):,}원" if value is not None else "정보 없음"))

    def choose_destination(destination_id):
        st.session_state["selected_destination_id"] = destination_id
        selected = next((x for x in result.get("recommendations", []) if str(x["destination_id"]) == destination_id), None)
        if selected:
            st.session_state["selected_destination_name"] = selected["city"]
            st.session_state.pop("selected_destination_alternative", None)
        else:
            selected = next((x for x in result.get("feasible_alternatives", []) if str(x["destination_id"]) == destination_id), None)
            if selected:
                st.session_state["selected_destination_name"] = selected["city"]
                st.session_state["selected_destination_alternative"] = selected
        for item in result.get("recommendations", []):
            key = f"recommended_radio_{item['destination_id']}"
            if str(item["destination_id"]) != destination_id and key in st.session_state:
                st.session_state[key] = None
        for item in result.get("feasible_alternatives", []):
            key = f"alternative_radio_{item['destination_id']}"
            if str(item["destination_id"]) != destination_id and key in st.session_state:
                st.session_state[key] = None

    recommended = result.get("recommendations", [])[:3]
    st.markdown(" ")
    if recommended:
        for idx, candidate in enumerate(recommended):
            did = str(candidate["destination_id"])
            registry_item = registry_by_id.get(did, {})
            with st.container(border=True):
                left, right = st.columns([.10,.90], vertical_alignment="center")
                with left:
                    st.radio(
                        f"{candidate['city']} 선택",
                        options=[did],
                        index=None,
                        format_func=lambda value: "",
                        key=f"recommended_radio_{did}",
                        label_visibility="collapsed",
                        on_change=choose_destination,
                        args=(did,),
                    )
                with right:
                    st.markdown(f'<div class="destination-name">{candidate["city"]}</div>', unsafe_allow_html=True)
                    summary = candidate.get("reason") or candidate.get("summary") or registry_item.get("city","")
                    summary = " ".join(str(summary).split())
                    st.markdown(f'<div class="destination-summary">{summary}</div>', unsafe_allow_html=True)
                    photo = destination_image(did)
                    if photo:
                        st.image(photo, use_container_width=True)
                    total = candidate.get("total_cost")
                    st.markdown(f'<div class="destination-cost">예상 총비용 · {f"{int(total):,}원" if total is not None else "정보 부족"}</div>', unsafe_allow_html=True)
                    with st.expander("비용 자세히 보기"):
                        cost_detail(candidate)
    else:
        st.info("현재 예산 조건에 맞는 추천 여행지가 없어요.")

    alternatives = result.get("feasible_alternatives", [])[:3]
    if alternatives:
        st.markdown('<div class="alternative-title">비용을 조정하면 떠날 수 있는 여행지</div>', unsafe_allow_html=True)
        for candidate in alternatives:
            did = str(candidate["destination_id"])
            with st.container(border=True):
                left, right = st.columns([.10,.90], vertical_alignment="center")
                with left:
                    st.radio(
                        f"{candidate['city']} 선택",
                        options=[did],
                        index=None,
                        format_func=lambda value: "",
                        key=f"alternative_radio_{did}",
                        label_visibility="collapsed",
                        on_change=choose_destination,
                        args=(did,),
                    )
                with right:
                    st.markdown(f'<div class="destination-name">{candidate["city"]}</div>', unsafe_allow_html=True)
                    st.markdown(f'<div class="small-cost">예상 비용 · {int(candidate["adjusted_cost"]):,}원</div>', unsafe_allow_html=True)

    st.markdown('<div class="alternative-title">여행지 직접 선택</div>', unsafe_allow_html=True)
    city_options = [x.get("city","") for x in registry]
    direct_city = st.selectbox("여행 지역", city_options, label_visibility="collapsed", key="direct_destination_choice")
    direct_item = next((x for x in registry if x.get("city")==direct_city), None)
    if direct_item and st.button("직접 선택한 여행지로 계속", key="pick_direct_destination", use_container_width=True):
        selected_id = str(direct_item["destination_id"])
        st.session_state["selected_destination_id"] = selected_id
        st.session_state["selected_destination_name"] = direct_city
        st.session_state.pop("selected_destination_alternative", None)
        for item in result.get("recommendations", []):
            key = f"recommended_radio_{item['destination_id']}"
            if key in st.session_state:
                st.session_state[key] = None
        for item in result.get("feasible_alternatives", []):
            key = f"alternative_radio_{item['destination_id']}"
            if key in st.session_state:
                st.session_state[key] = None
        st.rerun()

    st.markdown('<div class="result-submit">', unsafe_allow_html=True)
    if st.button("떠나자", type="primary", use_container_width=True, key="continue_from_destination_results"):
        selected_id = st.session_state.get("selected_destination_id")
        if not selected_id:
            st.warning("먼저 여행지를 선택해 주세요.")
        else:
            st.session_state["trip_request"]["destination_id"] = selected_id
            st.session_state["trip_request"]["destination"] = st.session_state["selected_destination_name"]
            st.session_state["destination_choice"] = st.session_state["selected_destination_name"]
            st.session_state["destination_confirmed"] = True
            st.session_state["discovery_page"] = "form"
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)
    st.stop()

# First page only until user submits the recommendation request.
st.stop()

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
