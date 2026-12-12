# 떠나자 (Ddeo-Naja)

대학생의 즉흥적인 여행 욕구를 현실적인 여행 계획으로 연결하는 AI 여행 계획·예산 최적화 서비스입니다.

## 핵심 기능
- 여행 조건 및 예산 입력
- 교통편·숙박·관광지·음식점 탐색
- RAG 기반 정보 검색 및 개인화 추천
- 0/1 Knapsack 기반 식비 조합 추천
- Graph 기반 관광지 이동 경로 최적화
- 선택 항목별 실시간 예산 관리

## 실행
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 비밀정보 관리
API 키는 로컬 `.streamlit/secrets.toml` 또는 Streamlit Community Cloud의 Secrets에 저장합니다. `.streamlit/secrets.toml`, `.env`, 개인 데이터와 API 키는 Git에 커밋하지 않습니다.

## 프로젝트 구조
- `app.py`: Streamlit 진입점 및 여행 조건 입력 화면
- `backend/`: 데이터 로딩, 외부 API, 추천·최적화 로직
- `components/`: 재사용 가능한 UI 컴포넌트
- `data/`: 로컬 개발용 데이터(기본적으로 Git 제외)

Colab에서 검증한 알고리즘은 의존성과 입력·출력 구조를 확인한 뒤 기능별로 이식합니다.