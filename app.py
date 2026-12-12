import streamlit as st

st.set_page_config(
    page_title="떠나자 | 나만의 여행 플래너",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.stApp { background: #F7F6F0; color: #263B32; }
.block-container { max-width: 1180px; padding-top: 2.2rem; }
.hero {
    background: linear-gradient(120deg, #244B3B, #527B61);
    color: white; padding: 2.2rem 2.5rem; border-radius: 22px;
    margin-bottom: 1.5rem;
}
.hero h1 { color: white; font-size: 2.5rem; margin: 0; }
.hero p { color: #E8EFE8; margin: .6rem 0 0; font-size: 1.05rem; }
.panel {
    background: white; border: 1px solid #E8E8DF; border-radius: 16px;
    padding: 1.2rem 1.4rem; margin-bottom: 1rem;
}
.small-muted { color: #718077; font-size: .9rem; }
div[data-testid="stMetric"] {
    background: white; border: 1px solid #E8E8DF;
    padding: 1rem; border-radius: 14px;
}
</style>
<div class="hero">
  <div style="font-size:.85rem;letter-spacing:.14em;">DDEO-NAJA TRAVEL AGENT</div>
  <h1>떠나자 ✈️</h1>
  <p>막연했던 여행 생각을, 나만의 현실적인 여행 계획으로.</p>
</div>
""", unsafe_allow_html=True)

st.subheader("어디로 떠나볼까요?")
st.write("여행 조건을 입력하면 교통·숙박·관광·식사와 예산을 함께 계획할 수 있어요.")

with st.container(border=True):
    c1, c2, c3 = st.columns(3)
    with c1:
        destination = st.selectbox(
            "여행 지역",
            ["강릉", "속초", "춘천", "전주", "경주", "여수", "군산", "통영"],
        )
    with c2:
        travelers = st.number_input("여행 인원", min_value=1, max_value=12, value=2)
    with c3:
        budget = st.number_input("총예산 (원)", min_value=10000, step=10000, value=300000)

    d1, d2 = st.columns(2)
    with d1:
        start_date = st.date_input("출발일")
    with d2:
        end_date = st.date_input("귀가일")

    interests = st.multiselect(
        "여행 취향",
        ["바다", "자연·힐링", "역사·문화", "사진·감성", "체험·액티비티", "맛집"],
        default=["자연·힐링", "맛집"],
    )
    if st.button("여행 계획 시작하기", type="primary", use_container_width=True):
        st.session_state["trip_request"] = {
            "destination": destination,
            "travelers": travelers,
            "budget": budget,
            "start_date": str(start_date),
            "end_date": str(end_date),
            "interests": interests,
        }
        st.success("여행 조건을 저장했어요. 다음 단계에서 교통편과 숙박을 연결할게요.")

if "trip_request" in st.session_state:
    req = st.session_state["trip_request"]
    st.subheader("현재 여행 조건")
    a, b, c = st.columns(3)
    a.metric("여행 지역", req["destination"])
    b.metric("인원", f'{req["travelers"]}명')
    c.metric("총예산", f'{req["budget"]:,}원')
    st.caption(f'{req["start_date"]} ~ {req["end_date"]} · 취향: {", ".join(req["interests"]) or "미선택"}')

st.divider()
st.markdown('<p class="small-muted">떠나자 · 여행 계획부터 예산 관리까지 한곳에서</p>', unsafe_allow_html=True)
