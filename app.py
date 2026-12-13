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
@import url('https://fonts.googleapis.com/css2?family=Gowun+Dodum&family=Jua&family=Nunito:wght@400;500;600;700;800&display=swap');
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] { background: #FFFFFF !important; color: #292633; font-family: 'Nunito','Jua',sans-serif; }
[data-testid="stHeader"] { background: rgba(255,255,255,.96) !important; }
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

.page-brand-heading { display:flex; align-items:center; gap:.7rem; margin:0 0 .6rem; }
.page-brand-logo { width:54px; height:54px; object-fit:contain; flex:0 0 auto; }
.page-brand-heading .setup-title,
.page-brand-heading .result-title,
.page-brand-heading .trip-title { margin:0 !important; }
@media (max-width:600px) {
  .page-brand-logo { width:42px; height:42px; }
  .page-brand-heading { gap:.5rem; }
}

/* Travel exploration segmented slide menu */
.stApp [data-testid="stSegmentedControl"] {
    background:#FFF9E9 !important;
    border:1px solid #F0E7D4 !important;
    border-radius:16px !important;
    padding:5px !important;
    gap:4px !important;
}
.stApp [data-testid="stSegmentedControl"] button {
    border:0 !important;
    border-radius:12px !important;
    color:#51485A !important;
    background:transparent !important;
    font-family:'Gowun Dodum','Nunito',sans-serif !important;
    font-size:1rem !important;
    min-height:2.8rem !important;
}
.stApp [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
    background:linear-gradient(100deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
    color:#292633 !important;
    box-shadow:0 2px 8px rgba(190,160,220,.18) !important;
}

/* Global palette inversion: white page canvas with soft-yellow content cards. */
body .stApp div[data-testid="stForm"],
body .stApp div[data-testid="stForm"] > form,
body .stApp div[data-testid="stCheckbox"],
body .stApp div[data-testid="stExpander"],
body .stApp div[data-testid="stMetric"],
body .stApp [class*="st-key-destination-card-"],
body .stApp [class*="st-key-transport-panel-"],
body .stApp [class*="st-key-stay-card-"]:not([class*="select-overlay"]),
body .stApp [class*="st-key-attraction-card-"]:not([class*="select-overlay"]),
body .stApp div.st-key-selected-menu-panel,
body .stApp div.st-key-budget-advice-panel,
body .stApp .cart-panel,
body .stApp .item-card {
    background:#FFF9E9 !important;
    background-color:#FFF9E9 !important;
}
body .stApp [class*="st-key-destination-card-"] > div,
body .stApp [class*="st-key-transport-panel-"] > div,
body .stApp [class*="st-key-stay-card-"]:not([class*="select-overlay"]) > div,
body .stApp [class*="st-key-attraction-card-"]:not([class*="select-overlay"]) > div,
body .stApp div.st-key-selected-menu-panel > div,
body .stApp div.st-key-budget-advice-panel > div {
    background-color:transparent !important;
}

.stApp:has(.onboarding-wrap),
.stApp:has(.onboarding-wrap) [data-testid="stAppViewContainer"],
.stApp:has(.onboarding-wrap) [data-testid="stMain"],
.stApp:has(.onboarding-wrap) .block-container {
    background:#FFFFFF !important;
}
.onboarding-wrap { min-height:68vh; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; padding:4rem 1rem 2rem; background:#FFFFFF; }
.onboarding-title { font-family:'Gowun Dodum','Nunito',sans-serif !important; font-size:clamp(4.7rem,10.8vw,8.2rem); line-height:1.25; letter-spacing:-.045em; color:#302B3A; margin:0 0 1.1rem; font-weight:400; }
.onboarding-brand { font-family:'Jua','Nunito',sans-serif !important; background:linear-gradient(100deg,#F28DBD 0%,#B49AE8 34%,#82B9EC 67%,#75CFA8 100%); -webkit-background-clip:text; background-clip:text; color:transparent; display:inline-block; }
/* Keep the first slogan line at its original size; enlarge only the brand word. */
.stApp:has(.onboarding-wrap) .onboarding-wrap h1.onboarding-title {
    font-size:clamp(2.35rem,5.4vw,4.1rem) !important;
    line-height:1.4 !important;
    width:100% !important;
    max-width:none !important;
    font-weight:400 !important;
}
.stApp:has(.onboarding-wrap) .onboarding-wrap h1.onboarding-title .onboarding-brand {
    font-size:clamp(4.7rem,10.8vw,8.2rem) !important;
    line-height:1.2 !important;
    font-weight:400 !important;
}
.onboarding-subtitle { font-family:'Gowun Dodum','Nunito',sans-serif; font-size:clamp(1rem,2vw,1.22rem); line-height:1.8; color:#777181; font-weight:600; }
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] { min-height:4.8rem; letter-spacing:.04em; }
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] p,
.block-container:has(.onboarding-wrap) div[data-testid="stButton"] button[kind="primary"] span { font-family:'Jua',sans-serif !important; font-size:2.1rem !important; line-height:1.15 !important; font-weight:400 !important; }
div[data-testid="stVerticalBlock"]:has(.onboarding-wrap) { gap: .5rem; }
</style>
""", unsafe_allow_html=True)

if not st.session_state.get("onboarding_started", False):
    st.markdown("""
    <div class="onboarding-wrap">
      <h1 class="onboarding-title" style="margin-bottom:0.25rem;">문득 삶이 낯설어질 땐<br><span class="onboarding-brand">떠나자</span></h1>
      <p class="onboarding-subtitle" style="text-align:center;margin:0;">예산에 맞춘 여행지 추천부터 실제 계획까지<br>나만의 국내 여행 준비</p>
    </div>
    """, unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.2, 1])
    with center:
        # Render the GIF with a native HTML img tag. st.image displays only
        # the first frame of animated GIFs in Streamlit.
        st.markdown(
            '<img src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EC%9B%80%EC%A7%81%EC%9D%B4%EB%8A%94%20%EB%A1%9C%EA%B3%A0.gif" '
            'alt="떠나자 움직이는 로고" style="display:block;width:220px;max-width:60vw;height:auto;margin:0 auto 0.8rem;">',
            unsafe_allow_html=True,
        )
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
if st.session_state.get("discovery_page") in ("loading", "itinerary_loading"):
    is_itinerary_loading = st.session_state.get("discovery_page") == "itinerary_loading"
    loading_message = "최종 일정표 만드는 중" if is_itinerary_loading else "추천 여행지를 찾는 중"
    progress_duration = "45s" if is_itinerary_loading else "22s"
    st.markdown("""
    <style>
    .stApp:has(.loading-wrap),
    .stApp:has(.loading-wrap) [data-testid="stAppViewContainer"],
    .stApp:has(.loading-wrap) [data-testid="stMain"],
    .stApp:has(.loading-wrap) .block-container {
        background:#FFFFFF !important;
    }
    .loading-wrap { position:fixed !important; inset:0 !important; z-index:999999 !important; width:100vw !important; height:100vh !important; min-height:100vh !important; margin:0 !important; padding:0 0 3.5rem !important; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; background:#FFFFFF !important; box-sizing:border-box; overflow:hidden !important; }
    .loading-title { font-family:'Jua',sans-serif; font-size:2.2rem; color:#393342; margin-bottom:1.5rem; }
    .loading-rainbow { font-family:'Jua',sans-serif; background:linear-gradient(100deg,#F28DBD,#B49AE8,#82B9EC,#75CFA8); -webkit-background-clip:text; background-clip:text; color:transparent; }
    .loading-logo { display:block; width:220px; max-width:60vw; height:auto; margin:0 auto; }
    .loading-message { position:absolute; left:0; right:0; bottom:3.1rem; text-align:center; font-family:'Gowun Dodum',sans-serif; font-size:1.15rem; color:#77717A; }
    .loading-progress-track { position:absolute; left:50%; bottom:.8rem; transform:translateX(-50%); width:min(94%,960px); height:8px !important; min-height:8px !important; max-height:8px !important; padding:0 !important; overflow:hidden; border:0 !important; border-radius:999px; background:transparent !important; box-shadow:none !important; box-sizing:border-box; }
    .loading-progress-fill { display:block; height:8px !important; min-height:8px !important; width:0%; padding:0 !important; border:0 !important; border-radius:999px; background:linear-gradient(90deg,#F28DBD 0%,#B49AE8 35%,#82B9EC 68%,#75CFA8 100%); animation:loadingFill 22s cubic-bezier(.18,.72,.28,1) forwards; }
    @keyframes loadingFill { 0% { width:0%; } 75% { width:82%; } 100% { width:92%; } }
    /* Loading state: hide all Streamlit element containers except the one holding the logo. */
    /* Loading screen must be the only visible block: hide all sibling and empty Streamlit containers. */
    .stApp:has(.loading-wrap) [data-testid="stMain"] .block-container > div:not(:has(.loading-wrap)),
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stElementContainer"]:not(:has(.loading-wrap)),
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stVerticalBlock"]:empty {
        display:none !important;
        min-height:0 !important;
        height:0 !important;
        margin:0 !important;
        padding:0 !important;
        border:0 !important;
        background:transparent !important;
        box-shadow:none !important;
    }
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stElementContainer"]:has(.loading-wrap) {
        display:block !important;
        width:100% !important;
        height:auto !important;
    }
    /* Remove any empty Streamlit placeholder panel below the loading artwork. */
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stElementContainer"]:empty,
    .stApp:has(.loading-wrap) [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] {
        display:none !important;
        border:0 !important;
        background:transparent !important;
        box-shadow:none !important;
    }
    .stApp:has(.loading-wrap) [data-testid="stMain"] .block-container {
        background:#FFFFFF !important;
        min-height:100vh !important;
        padding:0 !important;
        margin:0 !important;
    }
    .stApp:has(.loading-wrap) [data-testid="stMain"] {
        overflow:hidden !important;
    }
    .stApp:has(.loading-wrap) [data-testid="stStatusWidget"],
    .stApp:has(.loading-wrap) [data-testid="stDecoration"],
    .stApp:has(.loading-wrap) footer {
        display:none !important;
    }
    .stApp:has(.loading-wrap) [data-testid="stHeader"],
    .stApp:has(.loading-wrap) [data-testid="stToolbar"],
    .stApp:has(.loading-wrap) [data-testid="stSpinner"] {
        display:none !important;
        background:#FFFFFF !important;
    }
    </style>
    <div class="loading-wrap">
      <div class="loading-title" style="margin-bottom:0.5rem;"><span class="loading-rainbow">떠나자</span></div>
      <img class="loading-logo" src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EC%9B%80%EC%A7%81%EC%9D%B4%EB%8A%94%20%EB%A1%9C%EA%B3%A0.gif" alt="떠나자 움직이는 로고">
      <div class="loading-message">__LOADING_MESSAGE__</div>
      <div class="loading-progress-track" role="progressbar" aria-label="{loading_message}">
        <div class="loading-progress-fill" style="animation-duration:__PROGRESS_DURATION__"></div>
      </div>
    </div>
    """.replace("__LOADING_MESSAGE__", loading_message).replace("__PROGRESS_DURATION__", progress_duration), unsafe_allow_html=True)
    if is_itinerary_loading:
        # Prepare budget-saving advice before leaving the loading screen.
        cart = st.session_state.get("travel_cart", {"items": []})
        summary = calculate_cart_budget(cart)
        route_result = st.session_state.get("final_local_route_result")
        local_itinerary = route_result.get("itinerary") if route_result else None
        local_fare = (
            int(local_itinerary["total_fare"])
            if local_itinerary and local_itinerary.get("fare_complete")
            and local_itinerary.get("total_fare") is not None else 0
        )
        final_total = int(summary["total_cost"]) + local_fare
        if final_total > int(summary["budget"]):
            cart_signature = "|".join(
                f'{item.get("item_id")}:{item.get("quantity")}:{item.get("total_price")}'
                for item in cart.get("items", [])
            ) + f"|local:{local_fare}|budget:{summary['budget']}"
            advice_key = "budget_advice_" + __import__("hashlib").sha1(
                cart_signature.encode("utf-8")
            ).hexdigest()[:12]
            if st.session_state.get(advice_key) is None:
                try:
                    import json
                    from openai import OpenAI
                    api_key = get_secret("OPENAI_API_KEY")
                    if not api_key:
                        raise RuntimeError("OPENAI_API_KEY가 등록되어 있지 않습니다.")
                    client = OpenAI(api_key=api_key, timeout=35, max_retries=1)
                    cart_evidence = [
                        {
                            "category": item.get("category"),
                            "name": item.get("name"),
                            "quantity": int(item.get("quantity", 1)),
                            "total_price": int(item.get("total_price", 0)),
                        }
                        for item in cart.get("items", [])
                    ]
                    prompt = {
                        "budget": int(summary["budget"]),
                        "current_total": final_total,
                        "over_budget_amount": final_total - int(summary["budget"]),
                        "cart_items": cart_evidence,
                        "local_transport_fare": local_fare,
                        "travelers": int(st.session_state.get("trip_request", {}).get("travelers", 1)),
                    }
                    response = client.chat.completions.create(
                        model=__import__("os").getenv("DDEONAJA_CHAT_MODEL", "gpt-6.1-terra"),
                        response_format={"type": "json_object"},
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "너는 국내 여행 예산 절감 도우미다. 입력된 장바구니만 근거로 "
                                    "현실적인 절감 대안 2~4개를 한국어로 제안한다. "
                                    "이미 선택한 항목을 임의로 삭제하거나 실제 가격을 지어내지 않는다. "
                                    "절감액을 근거 없이 숫자로 단정하지 말고, 변경 방법과 예상 효과를 설명한다. "
                                    'JSON 형식 {"summary":"짧은 진단","suggestions":[{"title":"대안","detail":"실행 방법","target":"관련 항목"}]} 로 반환한다.'
                                ),
                            },
                            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
                        ],
                    )
                    parsed = json.loads(response.choices[0].message.content or "{}")
                    st.session_state[advice_key] = {
                        "summary": str(parsed.get("summary") or "장바구니 구성을 조정하면 예산을 줄일 수 있어요."),
                        "suggestions": [
                            item for item in parsed.get("suggestions", [])
                            if isinstance(item, dict) and item.get("title") and item.get("detail")
                        ][:4],
                    }
                except Exception:
                    st.session_state[advice_key] = {
                        "summary": "현재 선택한 항목을 조금 조정하면 예산을 줄일 수 있어요.",
                        "suggestions": [
                            {"title": "식사 구성 조정", "detail": "메뉴별 수량을 확인하고 꼭 필요한 수량만 남겨보세요.", "target": "식당/카페"},
                            {"title": "숙박비 비교", "detail": "선택한 객실 대신 더 저렴한 객실이나 숙소를 비교해 보세요.", "target": "숙박"},
                            {"title": "무료 관광지 활용", "detail": "입장료가 발생하는 장소보다 무료 관광지를 중심으로 일정을 구성해 보세요.", "target": "관광지"},
                        ],
                    }
        st.session_state["discovery_page"] = "itinerary"
        st.session_state.pop("loading_mode", None)
        st.rerun()
    else:
        try:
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

if st.session_state.get("discovery_page") not in ("loading", "results", "travel", "itinerary"):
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
    .setup-description { text-align:left; padding-left:0; box-sizing:border-box; color:#777181; font-size:1.05rem; font-weight:600; margin:0 0 0; }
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
      <div class="page-brand-heading"><img class="page-brand-logo" src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EB%A1%9C%EA%B3%A0.png" alt="떠나자 로고"><h1 class="setup-title">어디로든 <span class="setup-rainbow">떠나자</span></h1></div>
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
    /* Explicitly keyed destination card containers: style the real Streamlit wrapper. */
    [class*="st-key-destination-card-"] {
        background:#FFFFFF !important;
        background-color:#FFFFFF !important;
        border:1.5px solid #EEE5D5 !important;
        border-radius:22px !important;
        padding:1.15rem 1.25rem !important;
        margin:.75rem 0 !important;
        box-shadow:0 8px 24px rgba(55,45,25,.12) !important;
        overflow:visible !important;
    }
    [class*="st-key-destination-card-"] > div,
    [class*="st-key-destination-card-"] [data-testid="stHorizontalBlock"],
    [class*="st-key-destination-card-"] [data-testid="stColumn"],
    [class*="st-key-destination-card-"] [data-testid="stVerticalBlock"],
    [class*="st-key-destination-card-"] [data-testid="stElementContainer"] {
        background:transparent !important;
    }

    /* Streamlit's BaseWeb radio uses a hidden input followed by the visible circle. */
    div[data-testid="stRadio"] { min-height:100%; display:flex !important; align-items:center !important; justify-content:center !important; }
    div[data-testid="stRadio"] > label { display:none !important; }
    div[data-testid="stRadio"] [role="radiogroup"] { display:flex !important; align-items:center !important; justify-content:center !important; }
    div[data-testid="stRadio"] label[data-baseweb="radio"] {
        padding:.45rem !important; cursor:pointer !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"] > input + div {
        width:1.4rem !important; height:1.4rem !important;
        min-width:1.4rem !important; min-height:1.4rem !important;
        border:3px solid #292633 !important;
        border-radius:50% !important;
        background:#FFFFFF !important;
        box-shadow:none !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"] > input:checked + div,
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) > input + div {
        border:3px solid #292633 !important;
        background:linear-gradient(135deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
        box-shadow:none !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"] > input + div::before,
    div[data-testid="stRadio"] label[data-baseweb="radio"] > input + div::after {
        background:transparent !important;
        opacity:0 !important;
        content:none !important;
    }
    .destination-name { font-size:1.45rem; font-weight:800; color:#292633; margin:0 0 .35rem; }
    .destination-summary { font-size:1rem; color:#6E6876; line-height:1.4; margin:.1rem 0 .65rem; display:-webkit-box; -webkit-line-clamp:1; -webkit-box-orient:vertical; overflow:hidden; }
    .destination-cost { border:2px solid transparent; border-radius:15px; background:linear-gradient(#fff,#fff) padding-box,linear-gradient(100deg,#F7A8CF,#C6A8F5,#9BC8F5,#9BDDBB) border-box; padding:.7rem 1rem; font-size:1.2rem; font-weight:800; color:#292633; margin:.45rem 0; }
    .alternative-title { display:flex; align-items:center; min-height:3.6rem; box-sizing:border-box; font-size:1.55rem; line-height:1.35; font-weight:800; color:#292633; margin:1.2rem 0 1.2rem; padding:.6rem 0; }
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
    <div class="page-brand-heading"><img class="page-brand-logo" src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EB%A1%9C%EA%B3%A0.png" alt="떠나자 로고"><h1 class="result-title">추천 여행지로 <span class="result-rainbow">떠나자</span></h1></div>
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
            with st.container(key=f"destination-card-rec-{did}", border=True):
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
            with st.container(key=f"destination-card-alt-{did}", border=True):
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
            st.session_state["discovery_page"] = "travel"
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)
    st.stop()

# STEP 3 · 여행 탐색 및 장바구니
if st.session_state.get("discovery_page") in ("travel", "itinerary") and "trip_request" in st.session_state:
    req = st.session_state["trip_request"]

    # 선택한 여행지의 데이터는 진입 시 자동으로 준비합니다.
    try:
        current_destination_id = str(req.get("destination_id") or "")
        active_id = str(st.session_state.get("active_destination_id") or "")
        if "active_catalogs" not in st.session_state or active_id != current_destination_id:
            registry = load_destination_registry(data_dir)
            destination = next(
                (x for x in registry if str(x.get("destination_id")) == current_destination_id),
                None,
            )
            if destination is None:
                destination = next(
                    (x for x in registry if x.get("city", "").startswith(req.get("destination", ""))),
                    None,
                )
            if destination is None:
                st.error("선택한 여행지의 데이터를 찾을 수 없습니다.")
                st.stop()
            conditions = {
                "departure_date": req["departure_date"],
                "return_date": req["return_date"],
                "travelers": req["travelers"],
            }
            with st.spinner("여행 데이터를 준비하고 있어요..."):
                data, catalogs = load_and_prepare_destination(
                    destination["destination_id"], conditions, data_dir=data_dir
                )
            st.session_state["active_catalogs"] = catalogs
            st.session_state["active_city_transport_index"] = data["city_transport"]
            st.session_state["active_destination"] = destination
            st.session_state["active_destination_id"] = str(destination["destination_id"])
            st.session_state["travel_cart"] = create_travel_cart(
                destination_id=str(destination["destination_id"]),
                destination_name=destination.get("city", req["destination"]),
                budget=req["budget"],
                travelers=req["travelers"],
            )
            st.session_state["round_trip_transport_result"] = None
            st.session_state["discovery_page"] = "travel"
    except Exception as exc:
        st.error(f"여행 데이터를 불러오지 못했어요: {type(exc).__name__}: {exc}")
        st.stop()

    catalogs = st.session_state["active_catalogs"]
    destination_name = catalogs["destination"]["city"]
    cart = st.session_state["travel_cart"]
    summary = calculate_cart_budget(cart)

    st.markdown("""
    <style>
    .trip-title {font-family:'Nunito','Jua',sans-serif;font-size:clamp(2rem,4vw,3.1rem);font-weight:800;letter-spacing:-.04em;color:#292633;margin:.2rem 0 .35rem;}
    .trip-rainbow {background:linear-gradient(100deg,#F28DBD 0%,#B49AE8 34%,#82B9EC 67%,#75CFA8 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
    .trip-meta {color:#6E6876;font-size:1rem;font-weight:700;margin:.3rem 0 1.4rem;}
    .cart-panel {background:#fff;border:1px solid #EEE5D5;border-radius:22px;padding:1.35rem 1.5rem;margin:.6rem 0 1.5rem;box-shadow:0 8px 24px rgba(55,45,25,.07);}
    .cart-heading {font-size:1.35rem;font-weight:800;color:#292633;margin:0 0 .9rem;}
    .rainbow-track {width:100%;height:22px;border-radius:999px;background:#F0EDF2;overflow:hidden;margin:.25rem 0 1rem;}
    .rainbow-fill {height:100%;border-radius:999px;background:linear-gradient(90deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%);}
    .cart-numbers {display:flex;justify-content:space-between;gap:1rem;color:#5F5968;font-weight:700;font-size:.98rem;}
    .cart-numbers strong {color:#292633;font-size:1.12rem;}
    .item-card {background:#fff;border:1px solid #ECE7E0;border-radius:16px;padding:1rem 1.1rem;margin:.55rem 0;}
    .item-title {font-size:1.08rem;font-weight:800;color:#292633;margin-bottom:.25rem;}
    .item-detail {font-size:.9rem;color:#777181;}
    div.st-key-selected-menu-panel {
        background:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:20px !important;
        padding:1.2rem 1.35rem !important;
        margin:.8rem 0 1rem !important;
        box-shadow:0 8px 24px rgba(55,45,25,.07) !important;
    }
    div[class*="st-key-attraction-card-"] {
        background:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:18px !important;
        padding:1rem 1.1rem !important;
        margin:.6rem 0 !important;
        box-shadow:0 6px 18px rgba(55,45,25,.06) !important;
    }
    /* 카드 내부 투명 버튼을 전체 영역에 덮어 카드 어디를 눌러도 선택되게 합니다. */
    div[class*="st-key-stay-card-"],
    div[class*="st-key-attraction-card-"] {
        position:relative !important;
        cursor:pointer !important;
    }
    div[class*="st-key-stay-card-selected-"],
    div[class*="st-key-attraction-card-selected-"] {
        border:2px solid #B49AE8 !important;
        background:#FFFCFF !important;
    }
    div[class*="st-key-stay-card-"]:not([class*="select-overlay"])::before,
    div[class*="st-key-attraction-card-"]:not([class*="select-overlay"])::before {
        content:"";
        position:absolute;
        left:1.1rem;
        top:1.35rem;
        width:1rem;
        height:1rem;
        border:2px solid #8B8490;
        border-radius:50%;
        background:#fff;
        z-index:2;
        pointer-events:none;
    }
    div[class*="st-key-stay-card-selected-"]:not([class*="select-overlay"])::before,
    div[class*="st-key-attraction-card-selected-"]:not([class*="select-overlay"])::before {
        border:5px solid #B49AE8;
    }
    div[class*="st-key-stay-card-select-overlay-"],
    div[class*="st-key-attraction-card-select-overlay-"] {
        position:absolute !important;
        inset:0 !important;
        width:100% !important;
        height:100% !important;
        z-index:5 !important;
        margin:0 !important;
        padding:0 !important;
        pointer-events:none !important;
    }
    div[class*="st-key-stay-card-select-overlay-"] button,
    div[class*="st-key-attraction-card-select-overlay-"] button {
        position:absolute !important;
        inset:0 !important;
        display:block !important;
        width:100% !important;
        height:100% !important;
        min-height:100% !important;
        opacity:0.001 !important;
        cursor:pointer !important;
        padding:0 !important;
        margin:0 !important;
        border:0 !important;
        background:transparent !important;
        box-shadow:none !important;
        pointer-events:auto !important;
    }
    div[class*="st-key-add_stay_"],
    div[class*="st-key-add_attraction_"] {
        position:relative !important;
        z-index:10 !important;
    }
    /* Card selection overlay is invisible; only the explicit add button is styled. */
    div[class*="st-key-stay-select-"] button::before,
    div[class*="st-key-attraction-select-"] button::before {
        content:"";
        position:absolute;
        left:1rem;
        top:50%;
        transform:translateY(-50%);
        width:1.15rem;
        height:1.15rem;
        border:2px solid #8B8490;
        border-radius:50%;
        background:#fff;
    }
    div[class*="st-key-stay-select-selected-"] button::before,
    div[class*="st-key-attraction-select-selected-"] button::before {
        border:5px solid #B49AE8;
    }
    div[class*="st-key-stay-select-"] button:hover,
    div[class*="st-key-attraction-select-"] button:hover {
        border-color:#B49AE8 !important;
        background:#FFFCFF !important;
    }
    div[class*="st-key-attraction-card-"] [data-testid="stRadio"] {
        display:flex !important;
        align-items:center !important;
        justify-content:center !important;
        min-height:100% !important;
    }
    div[class*="st-key-attraction-card-"] [data-testid="stRadio"] label[data-baseweb="radio"] {
        padding:.4rem !important;
    }
    .attraction-card-title {
        font-size:1.3rem !important;
        line-height:1.45 !important;
        font-weight:800 !important;
        color:#292633 !important;
        margin:0 0 .25rem !important;
    }
    .attraction-card-image img {
        width:100% !important;
        max-width:120px !important;
        height:100px !important;
        object-fit:cover !important;
        border-radius:12px !important;
    }
    div[class*="st-key-stay-card-"] {
        background:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:18px !important;
        padding:.95rem 1.1rem !important;
        margin:.55rem 0 !important;
        box-shadow:0 6px 18px rgba(55,45,25,.06) !important;
    }
    div[class*="st-key-stay-card-"] [data-testid="stRadio"] {
        display:flex !important;
        align-items:center !important;
        justify-content:center !important;
        min-height:100% !important;
    }
    div[class*="st-key-stay-card-"] [data-testid="stRadio"] [role="radiogroup"] {
        justify-content:center !important;
    }
    div[class*="st-key-stay-card-"] [data-testid="stRadio"] label[data-baseweb="radio"] {
        padding:.4rem !important;
    }
    div[data-testid="stRadio"] label {font-weight:600;}
    /* Each radio option is presented as a compact selectable card. */
    div[data-testid="stRadio"] [role="radiogroup"] {gap:.45rem;}
    div[data-testid="stRadio"] label[data-baseweb="radio"] {
        background:#fff !important;border:1px solid #E9E3E9 !important;
        border-radius:14px !important;padding:.8rem 1rem !important;
        margin:.15rem 0 !important;min-height:3rem !important;
    }
    div[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
        border:1.5px solid #B49AE8 !important;
        background:linear-gradient(100deg,rgba(247,168,207,.13),rgba(198,168,245,.13),rgba(155,200,245,.13),rgba(155,221,187,.13)) !important;
    }
    div[data-testid="stTabs"] button {font-weight:800;}
    /* Stateful exploration navigation styled like compact tabs. */
    div[data-testid="stRadio"]:has(input[type="radio"]) {
        margin:.35rem 0 1.1rem !important;
    }
    div[data-testid="stRadio"]:has(input[type="radio"]) > label {
        display:none !important;
    }
    div[data-testid="stRadio"]:has(input[type="radio"]) [role="radiogroup"] {
        display:flex !important;
        flex-wrap:wrap !important;
        gap:.45rem !important;
    }
    div[data-testid="stRadio"]:has(input[type="radio"]) label[data-baseweb="radio"] {
        background:#FFFFFF !important;
        border:1px solid #E9E3E9 !important;
        border-radius:12px !important;
        padding:.55rem 1rem !important;
        min-height:2.7rem !important;
    }
    div[data-testid="stRadio"]:has(input[type="radio"]) label[data-baseweb="radio"]:has(input:checked) {
        background:linear-gradient(100deg,rgba(247,168,207,.25),rgba(198,168,245,.25),rgba(155,200,245,.25),rgba(155,221,187,.25)) !important;
        border:1.5px solid #B49AE8 !important;
    }
    div.st-key-search_round_trip_transport button {
        border-radius:10px !important;
        min-height:2.8rem !important;
        padding:.55rem 1.5rem !important;
    }
    /* 교통편: 라디오 버튼과 한 줄 데이터가 같은 행 안에서 정렬됩니다. */
    [class*="st-key-transport-radio-"] [data-testid="stRadio"] [role="radiogroup"] {
        display:flex !important;
        flex-direction:column !important;
        gap:0 !important;
        width:100% !important;
    }
    [class*="st-key-transport-radio-"] [data-testid="stRadio"] label[data-baseweb="radio"] {
        display:flex !important;
        align-items:center !important;
        width:100% !important;
        min-height:42px !important;
        height:42px !important;
        box-sizing:border-box !important;
        padding:0 .55rem !important;
        margin:0 !important;
        border:0 !important;
        border-bottom:1px solid #EAE4DC !important;
        border-radius:0 !important;
        background:transparent !important;
        box-shadow:none !important;
        gap:.8rem !important;
    }
    [class*="st-key-transport-radio-"] [data-testid="stRadio"] label[data-baseweb="radio"] > div:last-child {
        display:block !important;
        flex:1 1 auto !important;
        min-width:0 !important;
        overflow:hidden !important;
        white-space:pre !important;
        text-overflow:clip !important;
        font-family:ui-monospace,Consolas,monospace !important;
        font-size:.88rem !important;
        line-height:1.2 !important;
        letter-spacing:-.04em !important;
    }
    .transport-table-header {
        height:42px;
        display:flex;
        align-items:center;
        padding-left:2.8rem;
        border-bottom:1px solid #DCD4CA;
        color:#292633;
        font-family:ui-monospace,Consolas,monospace;
        font-size:.88rem;
        font-weight:800;
        letter-spacing:-.04em;
        white-space:pre;
        overflow:hidden;
    }
    div[class*="st-key-transport-panel-"] {
        background:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:20px !important;
        padding:1rem 1.15rem !important;
        margin:.65rem 0 1.1rem !important;
        box-shadow:0 7px 20px rgba(55,45,25,.06) !important;
    }
    div.st-key-add_transport_outbound button,
    div.st-key-add_transport_inbound button {
        width:100% !important;
        min-height:3.2rem !important;
        border:0 !important;
        border-radius:12px !important;
        background:linear-gradient(100deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:1.2rem !important;
        font-weight:400 !important;
        box-shadow:0 6px 16px rgba(160,125,185,.18) !important;
    }
    div.st-key-add_transport_outbound button *,
    div.st-key-add_transport_inbound button * {
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:1.2rem !important;
        font-weight:400 !important;
    }
    div.st-key-open_final_itinerary_bottom button,
    div.st-key-open_final_itinerary_bottom button * {
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:1.8rem !important;
        font-weight:400 !important;
    }
    div.st-key-open_final_itinerary_bottom button {
        min-height:4.2rem !important;
        border-radius:14px !important;
    }
    /* Overlay wrappers must never inherit the visible card styling. */
    div[class*="st-key-stay-card-select-overlay-"],
    div[class*="st-key-attraction-card-select-overlay-"] {
        position:absolute !important;
        inset:0 !important;
        width:100% !important;
        height:100% !important;
        z-index:5 !important;
        background:transparent !important;
        background-color:transparent !important;
        border:0 !important;
        border-radius:0 !important;
        padding:0 !important;
        margin:0 !important;
        box-shadow:none !important;
        overflow:visible !important;
    }
    div[class*="st-key-stay-card-select-overlay-"] > div,
    div[class*="st-key-attraction-card-select-overlay-"] > div {
        background:transparent !important;
        border:0 !important;
        padding:0 !important;
        margin:0 !important;
        box-shadow:none !important;
    }
    div[class*="st-key-stay-card-"]:not([class*="select-overlay"]),
    div[class*="st-key-attraction-card-"]:not([class*="select-overlay"]) {
        position:relative !important;
        background:#FFFFFF !important;
        background-color:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:18px !important;
        padding:1rem 1.1rem !important;
        margin:.6rem 0 !important;
        box-shadow:0 6px 18px rgba(55,45,25,.06) !important;
    }
    /* Move card content clear of the selection indicator. */
    div[class*="st-key-stay-card-"]:not([class*="select-overlay"]) > div:first-child,
    div[class*="st-key-attraction-card-"]:not([class*="select-overlay"]) > div:first-child {
        padding-left:2.1rem !important;
    }
    div[class*="st-key-stay-card-"]:not([class*="select-overlay"])::before,
    div[class*="st-key-attraction-card-"]:not([class*="select-overlay"])::before {
        left:1.05rem !important;
        top:1.15rem !important;
        transform:none !important;
        width:1.05rem !important;
        height:1.05rem !important;
        box-sizing:border-box !important;
    }
    div[class*="st-key-add_stay_"],
    div[class*="st-key-add_attraction_"] {
        display:flex !important;
        justify-content:flex-end !important;
        width:100% !important;
        position:relative !important;
        z-index:10 !important;
    }
    div[class*="st-key-add_stay_"] button,
    div[class*="st-key-add_attraction_"] button {
        display:inline-flex !important;
        align-items:center !important;
        justify-content:center !important;
        width:auto !important;
        min-width:0 !important;
        max-width:max-content !important;
        min-height:2.15rem !important;
        height:2.15rem !important;
        padding:.25rem .85rem !important;
        margin:0 !important;
        border:0 !important;
        border-radius:7px !important;
        background:linear-gradient(100deg,#F7A8CF 0%,#C6A8F5 35%,#9BC8F5 68%,#9BDDBB 100%) !important;
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:.9rem !important;
        font-weight:400 !important;
        box-shadow:0 3px 9px rgba(160,125,185,.14) !important;
    }
    div[class*="st-key-add_stay_"] button *,
    div[class*="st-key-add_attraction_"] button * {
        color:#292633 !important;
        font-family:'Jua','Nunito',sans-serif !important;
        font-size:.9rem !important;
        font-weight:400 !important;
    }
        /* Budget-saving recommendations: clear white card surface. */
    div.st-key-budget-advice-panel {
        background:#FFFFFF !important;
        background-color:#FFFFFF !important;
        border:1px solid #EAE4DD !important;
        border-radius:20px !important;
        padding:1.25rem 1.4rem !important;
        margin:1rem 0 1.3rem !important;
        box-shadow:0 7px 20px rgba(55,45,25,.06) !important;
    }
    div.st-key-budget-advice-panel [data-testid="stVerticalBlock"] {
        background:transparent !important;
    }
</style>
    """, unsafe_allow_html=True)

    if st.session_state.get("discovery_page") != "itinerary":
        title_prefix = destination_name
        last_char = title_prefix[-1] if title_prefix else ""
        has_final = bool(last_char and 0xAC00 <= ord(last_char) <= 0xD7A3 and (ord(last_char) - 0xAC00) % 28)
        final_index = (ord(last_char) - 0xAC00) % 28 if has_final else 0
        destination_particle = "로" if not has_final or final_index == 8 else "으로"
        st.markdown(
            f'<div class="page-brand-heading"><img class="page-brand-logo" src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EB%A1%9C%EA%B3%A0.png" alt="떠나자 로고">'
            f'<h1 class="trip-title"><span style="color:#292633">{title_prefix}{destination_particle}</span> '
            f'<span class="trip-rainbow">떠나자</span></h1></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="trip-meta">{req["travelers"]}명&nbsp;&nbsp;·&nbsp;&nbsp;'
            f'{int(req["budget"]):,}원&nbsp;&nbsp;·&nbsp;&nbsp;'
            f'{req["departure_date"]} ~ {req["return_date"]}</div>',
            unsafe_allow_html=True,
        )

        # 장바구니를 탐색 탭보다 위에 고정해 선택 결과를 계속 확인할 수 있게 합니다.
        summary = calculate_cart_budget(cart)
        ratio = 0 if summary["budget"] <= 0 else min(max(summary["total_cost"] / summary["budget"], 0), 1)
        st.markdown(
            f'<div class="cart-panel"><div class="cart-heading">🧳 나의 여행 장바구니</div>'
            f'<div class="rainbow-track"><div class="rainbow-fill" style="width:{ratio*100:.2f}%"></div></div>'
            f'<div class="cart-numbers"><span>총예산<br><strong>{summary["budget"]:,}원</strong></span>'
            f'<span style="text-align:right">남은 예산<br><strong>{summary["remaining_budget"]:,}원</strong></span></div></div>',
            unsafe_allow_html=True,
        )
        if cart.get("items"):
            for item in list(cart["items"]):
                c1, c2 = st.columns([5, 1])
                with c1:
                    note = " · 가격 미확보" if item.get("category") == "attraction" else ""
                    st.markdown(f'**{item["name"]}**{note} · {item["total_price"]:,}원')
                with c2:
                    if st.button("삭제", key=f"remove_{item['item_id']}", use_container_width=True):
                        remove_cart_item(cart, item["item_id"])
                        st.rerun()
        else:
            st.caption("교통편, 메뉴, 숙박, 관광지를 선택해 나만의 여행을 채워보세요.")

    if st.session_state.get("discovery_page") == "itinerary":
        st.divider()
        st.markdown('<div class="page-brand-heading"><img class="page-brand-logo" src="https://raw.githubusercontent.com/springhaze2140/ddeo-naja-agent/main/%EB%A1%9C%EA%B3%A0.png" alt="떠나자 로고"><h2 class="trip-title">나의 <span class="trip-rainbow">최종 일정표</span></h2></div>', unsafe_allow_html=True)

        # 장바구니에 담은 관광지 중 좌표가 있는 장소를 골라 현지 교통 경로를 계산합니다.
        cart_attractions = [
            item for item in cart.get("items", [])
            if item.get("category") == "attraction"
        ]
        attraction_catalog = catalogs.get("attractions", [])
        place_by_id = {str(place.get("id")): place for place in attraction_catalog}
        eligible_cart_places = []
        for item in cart_attractions:
            content_id = str(item.get("metadata", {}).get("contentid", ""))
            place = place_by_id.get(content_id)
            if place and place.get("latitude") is not None and place.get("longitude") is not None:
                eligible_cart_places.append(place)

        route_result = None
        route_request_id = None
        selected_places = []
        if len(eligible_cart_places) >= 2:
            st.markdown("#### 관광지 간 현지 교통비")
            st.caption("장바구니에 담은 관광지 중 2~6곳을 선택하면 ODsay 대중교통 경로와 도보 대체 경로를 조회해 이동 순서를 최적화합니다.")
            eligible_names = list(dict.fromkeys(place["name"] for place in eligible_cart_places))
            default_names = eligible_names[:6]
            selected_names = st.multiselect(
                "경로에 포함할 관광지 (2~6곳)",
                options=eligible_names,
                default=default_names,
                max_selections=6,
                key="final_route_selected_names",
            )
            selected_places = [
                place for place in eligible_cart_places
                if place["name"] in selected_names
            ]
            if len(selected_places) >= 2:
                start_name = st.selectbox(
                    "첫 번째로 방문할 관광지",
                    options=selected_names,
                    key="final_route_start_name",
                )
                start_place = next(place for place in selected_places if place["name"] == start_name)
                route_request_id = (
                    "|".join(sorted(str(place["id"]) for place in selected_places))
                    + "|" + str(start_place["id"])
                )
                odsay_web_key = get_secret("ODSAY_WEB_KEY")
                if not odsay_web_key:
                    st.warning("ODSAY_WEB_KEY가 Streamlit Secrets에 등록되어 있지 않습니다.")
                else:
                    browser_result = odsay_web_route_component(
                        api_key=odsay_web_key,
                        vertices=[
                            {
                                "id": str(place["id"]),
                                "name": place["name"],
                                "latitude": place["latitude"],
                                "longitude": place["longitude"],
                            }
                            for place in selected_places
                        ],
                        request_id=route_request_id,
                        key="final_itinerary_odsay_" + str(st.session_state["active_destination_id"]),
                    )
                    if browser_result and browser_result.get("request_id") == route_request_id:
                        if browser_result.get("ok"):
                            normalized_places = [
                                {**place, "id": str(place["id"])}
                                for place in selected_places
                            ]
                            optimized = optimize_visit_order(
                                browser_result["graph"],
                                normalized_places,
                                str(start_place["id"]),
                            )
                            local_itinerary = build_itinerary(
                                optimized, browser_result["graph"], normalized_places,
                                travelers=int(req["travelers"]),
                            ) if optimized.get("success") else None
                            route_result = {
                                "graph": browser_result["graph"],
                                "errors": browser_result.get("errors", []),
                                "result": optimized,
                                "itinerary": local_itinerary,
                                "vertices": normalized_places,
                                "request_id": route_request_id,
                            }
                            st.session_state["final_local_route_result"] = route_result
                            st.session_state["final_local_route_request_id"] = route_request_id
                        else:
                            st.error("ODsay 경로 조회 실패: " + browser_result.get("error", "알 수 없는 오류"))
                    if st.button("경로 조회 결과 초기화", key="reset_local_odsay_result"):
                        st.session_state.pop("final_local_route_result", None)
                        st.session_state.pop("final_local_route_request_id", None)
                        st.rerun()
            else:
                st.info("현지 교통비를 계산하려면 관광지를 2곳 이상 선택해 주세요.")
        elif cart_attractions:
            st.info("장바구니에 담긴 관광지 중 좌표 정보가 있는 장소가 2곳 이상이어야 현지 교통비를 계산할 수 있어요.")
        else:
            st.caption("관광지를 장바구니에 담으면 관광지 간 현지 교통비를 계산할 수 있어요.")

        if route_request_id and st.session_state.get("final_local_route_request_id") == route_request_id:
            route_result = st.session_state.get("final_local_route_result")

        local_itinerary = route_result.get("itinerary") if route_result else None
        local_fare = (
            int(local_itinerary["total_fare"])
            if local_itinerary and local_itinerary.get("fare_complete")
            and local_itinerary.get("total_fare") is not None else 0
        )
        summary = calculate_cart_budget(cart)
        final_total = int(summary["total_cost"]) + local_fare
        final_remaining = int(summary["budget"]) - final_total
        ratio = 0 if summary["budget"] <= 0 else min(max(final_total / summary["budget"], 0), 1)
        st.markdown(
            f'<div class="cart-panel"><div class="cart-heading">최종 여행 예산</div>'
            f'<div class="rainbow-track"><div class="rainbow-fill" style="width:{ratio*100:.2f}%"></div></div>'
            f'<div class="cart-numbers"><span>총예산<br><strong>{summary["budget"]:,}원</strong></span>'
            f'<span style="text-align:right">남은 예산<br><strong>{final_remaining:,}원</strong></span></div>'
            f'<div style="margin-top:.8rem;color:#6E6876;font-weight:700">장바구니 {summary["total_cost"]:,}원'
            f' + 현지 교통비 {local_fare:,}원</div></div>',
            unsafe_allow_html=True,
        )

        # 예산 초과 시 장바구니 구성을 근거로 LLM 절감 대안을 제시합니다.
        if final_total > int(summary["budget"]):
            st.warning(f"현재 예산을 {final_total - int(summary['budget']):,}원 초과했어요.")
            cart_signature = "|".join(
                f'{item.get("item_id")}:{item.get("quantity")}:{item.get("total_price")}'
                for item in cart.get("items", [])
            ) + f"|local:{local_fare}|budget:{summary['budget']}"
            advice_key = "budget_advice_" + __import__("hashlib").sha1(
                cart_signature.encode("utf-8")
            ).hexdigest()[:12]
            advice = st.session_state.get(advice_key)

            if advice is None:
                try:
                    import json
                    from openai import OpenAI
                    api_key = get_secret("OPENAI_API_KEY")
                    if not api_key:
                        raise RuntimeError("OPENAI_API_KEY가 등록되어 있지 않습니다.")
                    client = OpenAI(api_key=api_key, timeout=35, max_retries=1)
                    cart_evidence = [
                        {
                            "category": item.get("category"),
                            "name": item.get("name"),
                            "quantity": int(item.get("quantity", 1)),
                            "total_price": int(item.get("total_price", 0)),
                        }
                        for item in cart.get("items", [])
                    ]
                    prompt = {
                        "budget": int(summary["budget"]),
                        "current_total": final_total,
                        "over_budget_amount": final_total - int(summary["budget"]),
                        "cart_items": cart_evidence,
                        "local_transport_fare": local_fare,
                        "travelers": int(req["travelers"]),
                    }
                    response = client.chat.completions.create(
                        model=__import__("os").getenv("DDEONAJA_CHAT_MODEL", "gpt-6.1-terra"),
                        response_format={"type": "json_object"},
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "너는 국내 여행 예산 절감 도우미다. 입력된 장바구니만 근거로 "
                                    "현실적인 절감 대안 2~4개를 한국어로 제안한다. "
                                    "이미 선택한 항목을 임의로 삭제하거나 실제 가격을 지어내지 않는다. "
                                    "절감액을 근거 없이 숫자로 단정하지 말고, 변경 방법과 예상 효과를 설명한다. "
                                    'JSON 형식 {"summary":"짧은 진단","suggestions":[{"title":"대안","detail":"실행 방법","target":"관련 항목"}]} 로 반환한다.'
                                ),
                            },
                            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
                        ],
                    )
                    parsed = json.loads(response.choices[0].message.content or "{}")
                    advice = {
                        "summary": str(parsed.get("summary") or "장바구니 구성을 조정하면 예산을 줄일 수 있어요."),
                        "suggestions": [
                            item for item in parsed.get("suggestions", [])
                            if isinstance(item, dict) and item.get("title") and item.get("detail")
                        ][:4],
                    }
                    st.session_state[advice_key] = advice
                except Exception:
                    advice = {
                        "summary": "현재 선택한 항목을 조금 조정하면 예산을 줄일 수 있어요.",
                        "suggestions": [
                            {"title": "식사 구성 조정", "detail": "메뉴별 수량을 확인하고 꼭 필요한 수량만 남겨보세요.", "target": "식당/카페"},
                            {"title": "숙박비 비교", "detail": "선택한 객실 대신 더 저렴한 객실이나 숙소를 비교해 보세요.", "target": "숙박"},
                            {"title": "무료 관광지 활용", "detail": "입장료가 발생하는 장소보다 무료 관광지를 중심으로 일정을 구성해 보세요.", "target": "관광지"},
                        ],
                    }
                    st.session_state[advice_key] = advice

            with st.container(key="budget-advice-panel", border=True):
                st.markdown("#### 💡 예산 절감 대안")
                st.write(advice["summary"])
                for suggestion in advice.get("suggestions", []):
                    st.markdown(f'**{suggestion.get("title", "절감 대안")}**')
                    st.write(suggestion.get("detail", ""))
                    if suggestion.get("target"):
                        st.caption(f'관련 항목 · {suggestion["target"]}')
        elif final_total <= int(summary["budget"]):
            st.success("현재 여행 계획이 총예산 안에 들어와 있어요.")

        if local_itinerary:
            if local_itinerary.get("fare_complete"):
                st.success(
                    f'관광지 방문 순서 최적화 완료 · 총 이동 {local_itinerary["total_duration_min"]}분 · '
                    f'현지 교통비 {local_fare:,}원'
                )
            else:
                st.warning("일부 구간의 운임을 확인하지 못했어요. 확인된 전체 운임 합계는 최종 예산에서 제외했습니다.")
                st.caption(f'총 이동 시간: {local_itinerary["total_duration_min"]}분')
            with st.expander("관광지 간 이동 경로 상세 보기"):
                st.dataframe(local_itinerary["itinerary"], use_container_width=True, hide_index=True)
                if route_result.get("errors"):
                    st.caption(f'조회에 실패한 구간 {len(route_result["errors"])}개는 도보 대체 여부를 확인해 주세요.')
        elif len(selected_places) >= 2:
            st.caption("위의 ODsay 경로 조회 버튼을 눌러 관광지 간 이동 시간과 요금을 계산해 주세요.")

        schedule = []
        start_day = date.fromisoformat(req["departure_date"])
        end_day = date.fromisoformat(req["return_date"])
        day_count = max(1, (end_day - start_day).days + 1)
        outbound = next((x for x in cart.get("items", []) if x.get("slot") == "outbound"), None)
        inbound = next((x for x in cart.get("items", []) if x.get("slot") == "inbound"), None)
        attractions = [x for x in cart.get("items", []) if x.get("category") == "attraction"]
        foods = [x for x in cart.get("items", []) if x.get("category") == "food"]
        stays = [x for x in cart.get("items", []) if x.get("category") == "accommodation"]

        def add_schedule(day_no, order_no, row):
            row["_day_order"] = day_no
            row["_item_order"] = order_no
            schedule.append(row)

        if outbound:
            meta = outbound.get("metadata", {})
            add_schedule(1, 0, {"일차":"1일 차","구분":"가는 교통편","일정":outbound["name"],
                               "시간":f'{meta.get("departure_time","")} ~ {meta.get("arrival_time","")}',
                               "예산":f'{outbound["total_price"]:,}원'})

        optimized_route_ids = (
            [str(value) for value in route_result["result"]["route"]]
            if route_result and route_result.get("result", {}).get("success") else []
        )
        route_places_by_id = {
            str(place["id"]): place for place in (route_result or {}).get("vertices", [])
        }
        attractions_by_day = {}
        if optimized_route_ids:
            for idx, place_id in enumerate(optimized_route_ids):
                place = route_places_by_id[place_id]
                day_no = min(day_count, idx * day_count // max(1, len(optimized_route_ids)) + 1)
                attractions_by_day.setdefault(day_no, []).append(place)
                if idx < len(optimized_route_ids) - 1:
                    next_id = optimized_route_ids[idx + 1]
                    edge = route_result["graph"].get(place_id, {}).get(next_id, {})
                    fare = edge.get("price")
                    fare_text = f'{int(fare) * int(req["travelers"]):,}원' if fare is not None else "요금 미확인"
                    mode = "도보" if edge.get("source") == "straight_line_walking_estimate" else "대중교통"
                    add_schedule(day_no, 20 + idx * 20, {
                        "일차":f"{day_no}일 차","구분":"관광지 간 이동",
                        "일정":f'{place["name"]} → {route_places_by_id[next_id]["name"]}',
                        "시간":f'{edge.get("duration_min", 0)}분 · {mode}',"예산":fare_text,
                    })
        else:
            for idx, item in enumerate(attractions):
                day_no = min(day_count, idx * day_count // max(1, len(attractions)) + 1)
                attractions_by_day.setdefault(day_no, []).append(item)

        foods_by_day = {}
        for idx, item in enumerate(foods):
            day_no = idx % day_count + 1
            foods_by_day.setdefault(day_no, []).append(item)

        # Day-by-day ordering: attractions and meals are interleaved instead of grouped by category.
        for day_no in range(1, day_count + 1):
            day_attractions = attractions_by_day.get(day_no, [])
            day_foods = foods_by_day.get(day_no, [])
            for idx, place in enumerate(day_attractions):
                add_schedule(day_no, 10 + idx * 20, {
                    "일차":f"{day_no}일 차","구분":"관광지","일정":place["name"],
                    "시간":"최적 방문 순서" if optimized_route_ids else "자유 일정","예산":"입장료 미포함",
                })
            for idx, item in enumerate(day_foods):
                # Place meals between attraction entries when exact meal times are not supplied.
                meal_order = 15 + idx * 20
                add_schedule(day_no, meal_order, {
                    "일차":f"{day_no}일 차","구분":"식사","일정":item["name"],
                    "시간":"식사 시간은 직접 조정","예산":f'{item["total_price"]:,}원',
                })

        for idx, item in enumerate(stays):
            for day_no in range(1, day_count + 1):
                add_schedule(day_no, 90 + idx, {
                    "일차":f"{day_no}일 차","구분":"숙박","일정":item["name"],
                    "시간":"체크인·체크아웃 확인","예산":f'{item["total_price"]:,}원' if day_no == 1 else "숙박 포함",
                })
        if inbound:
            meta = inbound.get("metadata", {})
            add_schedule(day_count, 100, {"일차":f"{day_count}일 차","구분":"돌아오는 교통편","일정":inbound["name"],
                                          "시간":f'{meta.get("departure_time","")} ~ {meta.get("arrival_time","")}',
                                          "예산":f'{inbound["total_price"]:,}원'})
        schedule.sort(key=lambda row: (row["_day_order"], row["_item_order"]))
        schedule = [{key: value for key, value in row.items() if not key.startswith("_")}
                    for row in schedule]
        if schedule:
            st.dataframe(schedule, use_container_width=True, hide_index=True)
        else:
            st.info("장바구니에 항목을 담으면 이곳에 일정표가 자동으로 정리됩니다.")
        if st.button("여행 탐색으로 돌아가기", key="back_to_trip_explore"):
            st.session_state["discovery_page"] = "travel"
            st.rerun()
        st.stop()

    # Segmented navigation: tab-like slide menu that preserves selection on rerun.
    selected_explore_tab = st.segmented_control(
        "여행 탐색",
        ["왕복 교통편", "숙박", "식당/카페", "관광지"],
        key="travel_explore_tab",
        label_visibility="collapsed",
        selection_mode="single",
        default="왕복 교통편",
        width="stretch",
    )

    if selected_explore_tab == "왕복 교통편":
        if st.button("검색", key="search_round_trip_transport", type="primary"):
            try:
                today_kst = __import__("datetime").datetime.now(ZoneInfo("Asia/Seoul")).date()
                same_day_outbound = date.fromisoformat(req["departure_date"]) == today_kst
                policy = {
                    "earliest_departure": "06:00",
                    "latest_destination_arrival": "23:59" if same_day_outbound else "14:00",
                    "earliest_return_departure": "16:00",
                    "latest_home_arrival": "23:59",
                }
                with st.spinner("교통편을 찾고 있어요..."):
                    transport_result = search_round_trip_transport(
                        st.session_state["active_city_transport_index"],
                        req["origin_city"], destination_name,
                        req["departure_date"], req["return_date"],
                        int(req["travelers"]), secrets=st.secrets,
                        policy=policy, max_route_pairs=6,
                    )
                st.session_state["round_trip_transport_result"] = transport_result
            except Exception as exc:
                st.error(f"교통편 검색에 실패했어요: {type(exc).__name__}: {exc}")

        transport_result = st.session_state.get("round_trip_transport_result")
        if transport_result and transport_result.get("destination_city") == destination_name:
            for direction, heading in [("outbound", "가는 편"), ("inbound", "돌아오는 편")]:
                options = sorted(
                    transport_result.get(direction, []),
                    key=lambda row: str(row.get("departure_time", "")),
                )
                with st.container(key=f"transport-panel-{direction}", border=True):
                    st.markdown(f"#### {heading}")
                    if not options:
                        st.caption("조회된 교통편이 없습니다.")
                        continue

                    import unicodedata

                    def display_width(value):
                        return sum(
                            2 if unicodedata.east_asian_width(ch) in ("F", "W", "A") else 1
                            for ch in str(value)
                        )

                    def fit_cell(value, width):
                        value = str(value)
                        while value and display_width(value) > width:
                            value = value[:-1]
                        return value + " " * max(0, width - display_width(value))

                    widths = (8, 22, 15, 12)

                    def format_transport_row(row):
                        departure_time = str(row.get("departure_time", ""))[-8:-3]
                        route = f'{row.get("departure", "")} → {row.get("arrival", "")}'
                        train_type = f'{row.get("type", "")} {row.get("grade", "")}'.strip()
                        total_price = f'{int(row.get("total_price", 0)):,}원'
                        return (
                            fit_cell(departure_time, widths[0]) + " │ " +
                            fit_cell(route, widths[1]) + " │ " +
                            fit_cell(train_type, widths[2]) + " │ " +
                            fit_cell(total_price, widths[3])
                        )

                    header = (
                        fit_cell("시각", widths[0]) + " │ " +
                        fit_cell("출발지 → 도착지", widths[1]) + " │ " +
                        fit_cell("열차 종류", widths[2]) + " │ " +
                        fit_cell("총 가격", widths[3])
                    )
                    st.markdown(
                        f'<div class="transport-table-header">{header}</div>',
                        unsafe_allow_html=True,
                    )

                    with st.container(height=365, border=False):
                        with st.container(key=f"transport-radio-{direction}"):
                            selected_idx = st.radio(
                                f"{heading} 선택",
                                options=list(range(len(options))),
                                index=0,
                                format_func=lambda i, rows=options: format_transport_row(rows[i]),
                                key=f"selected_transport_card_v2_{direction}",
                                label_visibility="collapsed",
                            )

                    if not isinstance(selected_idx, int) or not (0 <= selected_idx < len(options)):
                        selected_idx = 0
                    option = options[selected_idx]

                    if st.button(
                        "가는 편 장바구니에 담기" if direction == "outbound" else "오는 편 장바구니에 담기",
                        key=f"add_transport_{direction}",
                        use_container_width=True,
                    ):
                        add_or_update_cart_item(
                            cart, f'{option["departure"]} → {option["arrival"]} ({option["type"]}, {option["grade"]})',
                            "transport", int(option["price"]), quantity=int(req["travelers"]),
                            source="TAGO 실제 요청 날짜 조회 운임", is_estimate=False,
                            metadata=option, slot=direction,
                        )
                        st.rerun()

    elif selected_explore_tab == "식당/카페":
        food_rows = catalogs.get("food", [])
        restaurant_names = sorted({x.get("restaurant_name", "") for x in food_rows if x.get("restaurant_name")})
        restaurant_query = st.text_input("음식점 검색", key="restaurant_search")
        cuisine_filter = st.selectbox("음식 종류", ["전체", "한식", "중식", "일식", "양식", "기타요식업"], key="restaurant_cuisine")
        visible_restaurants = []
        for restaurant in restaurant_names:
            rows = [x for x in food_rows if x.get("restaurant_name") == restaurant]
            if restaurant_query and restaurant_query.lower() not in restaurant.lower():
                continue
            if cuisine_filter != "전체":
                rows = [x for x in rows if x.get("cuisine_type") == cuisine_filter]
            if rows:
                visible_restaurants.append(restaurant)

        selected_restaurant = st.session_state.get("selected_restaurant_for_menu")
        if selected_restaurant not in visible_restaurants:
            selected_restaurant = None

        st.markdown("#### 음식점 선택")
        restaurant_cols = st.columns(3)
        for idx, restaurant in enumerate(visible_restaurants[:30]):
            with restaurant_cols[idx % 3]:
                if st.button(
                    restaurant,
                    key=f"restaurant_card_{idx}_{abs(hash(restaurant))}",
                    use_container_width=True,
                    type="primary" if selected_restaurant == restaurant else "secondary",
                ):
                    st.session_state["selected_restaurant_for_menu"] = restaurant
                    st.rerun()

        if selected_restaurant:
            with st.container(key="selected-menu-panel", border=True):
                st.markdown(f"#### {selected_restaurant} 메뉴")
                menu_rows = [x for x in food_rows if x.get("restaurant_name") == selected_restaurant]
                if cuisine_filter != "전체":
                    menu_rows = [x for x in menu_rows if x.get("cuisine_type") == cuisine_filter]

                for food in menu_rows:
                    left, price_col, quantity_col, action_col = st.columns(
                        [4, 1.5, 1.5, 1], vertical_alignment="center"
                    )
                    with left:
                        st.markdown(f'**{food["menu_name"]}**')
                    with price_col:
                        st.markdown(f'{int(food["price"]):,}원')
                    with quantity_col:
                        quantity = st.number_input(
                            "수량",
                            min_value=1,
                            max_value=30,
                            value=1,
                            step=1,
                            key=f'food_quantity_{food["id"]}',
                            label_visibility="collapsed",
                        )
                    with action_col:
                        if st.button("담기", key=f'add_food_{food["id"]}', use_container_width=True):
                            add_or_update_cart_item(
                                cart, f'{selected_restaurant} - {food["menu_name"]}', "food",
                                int(food["price"]), quantity=int(quantity),
                                source=food.get("price_source", "등록 가격"),
                                is_estimate=food.get("is_estimate", False),
                                metadata=food, slot=f'food_{food["id"]}',
                            )
                            st.rerun()
        elif visible_restaurants:
            st.caption("음식점을 선택하면 메뉴와 가격을 확인할 수 있어요.")

    elif selected_explore_tab == "숙박":
        stay_query = st.text_input("숙박시설 검색", key="stay_search")
        stays = filter_accommodation_catalog(
            catalogs.get("accommodations", []), keyword=stay_query or None,
        )
        for stay in stays[:40]:
            stay_id = str(stay["id"])
            selected_stay = st.session_state.get("selected_stay_id") == stay_id
            card_key = f"stay-card-selected-{stay_id}" if selected_stay else f"stay-card-{stay_id}"
            with st.container(key=card_key, border=True):
                st.markdown(f'**{stay["name"]} · {stay["room_name"]}**')
                st.caption(f'{stay["nights"]}박 · {stay["room_count"]}개 객실 · {stay["price"]:,}원')
                st.caption(f'1인 부담 약 {round(stay["total_price_per_person"]):,}원')

                if st.button(" ", key=f"stay-card-select-overlay-{stay_id}", help="카드 선택"):
                    st.session_state["selected_stay_id"] = stay_id
                    st.rerun()

                if selected_stay and st.button("숙박 장바구니에 담기", key=f'add_stay_{stay_id}'):
                    add_or_update_cart_item(
                        cart, f'{stay["name"]} - {stay["room_name"]}',
                        "accommodation", int(stay["price"]), quantity=1,
                        source=stay.get("price_source", "객실 가격 데이터"),
                        is_estimate=True, metadata=stay, slot="selected_accommodation",
                    )
                    st.rerun()

    elif selected_explore_tab == "관광지":
        attraction_query = st.text_input("관광지 검색", key="attraction_search")
        found = filter_attractions(
            catalogs.get("attractions", []), attraction_query or None,
            "전체", "전체", "전체", False, False,
        )
        # Keep the attraction catalog in a fixed-height scroll area so the page stays compact.
        with st.container(height=620, border=False):
            for place in found[:40]:
                place_id = str(place["id"])
                selected_place = st.session_state.get("selected_attraction_id") == place_id
                card_key = f"attraction-card-selected-{place_id}" if selected_place else f"attraction-card-{place_id}"
                with st.container(key=card_key, border=True):
                    title_col, image_col = st.columns([5.2, 1.25], vertical_alignment="center")
                    with title_col:
                        st.markdown(f'**{place["name"]}**')
                        st.caption(f'{place.get("category","관광지")} · {place.get("address","")}')
                        if place.get("overview"):
                            st.write(place["overview"])
                    with image_col:
                        if place.get("image_url"):
                            st.image(place["image_url"], width=120)

                    if st.button(" ", key=f"attraction-card-select-overlay-{place_id}", help="카드 선택"):
                        st.session_state["selected_attraction_id"] = place_id
                        st.rerun()

                    if selected_place and st.button("관광지 장바구니에 담기", key=f'add_attraction_{place_id}'):
                        add_or_update_cart_item(
                            cart, place["name"], "attraction", 0, quantity=1,
                            source=place.get("source", "TourAPI"), is_estimate=True,
                            metadata={"contentid": place["id"], "address": place.get("address"),
                                      "image_url": place.get("image_url"), "price_status": "입장료 미확보"},
                            slot=f'attraction_{place_id}',
                        )
                        st.rerun()

    st.divider()
    if st.button("최종 일정표로 이동", key="open_final_itinerary_bottom", type="primary", use_container_width=True):
        st.session_state["discovery_page"] = "itinerary_loading"
        st.session_state["loading_mode"] = "itinerary"
        st.rerun()

