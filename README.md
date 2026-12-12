# 떠나자 (Ddeo-Naja)

대학생의 즉흥적인 여행 욕구를 현실적인 여행 계획으로 연결하는 AI 여행 계획·예산 최적화 서비스입니다.

## 핵심 기능 목표
- 여행 조건 및 예산 입력
- 교통편·숙박·관광지·음식점 탐색
- RAG 기반 정보 검색 및 개인화 추천
- 0/1 Knapsack 기반 식비 조합 추천
- Graph 기반 관광지 이동 경로 최적화
- 선택 항목별 실시간 예산 관리

## 현재 백엔드 이식 상태
- `backend/cart.py`: 장바구니 CRUD 및 예산 계산 이식
- `backend/knapsack.py`: 0/1 Knapsack 및 음식 메뉴 후보 생성 이식
- `backend/graph.py`: 방향 그래프, 도보 간선 추정, Dijkstra, 방문 순서 탐색, 일정·운임 계산 이식
- `backend/odsay.py`: 서버 측 ODsay 호출 래퍼
- `backend/rag.py`: ChromaDB 검색, OpenAI 임베딩 및 LLM 재랭킹 이식
- `backend/data_loader.py`: JSON 데이터 로더
- 아직 교통편·숙박·관광지·음식점 전체 수집/검색 파이프라인은 이식 및 검증 중입니다.

## 로컬 실행
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Bundled dataset deployment
- Upload the approved `travel_agent_final_20261213_014604.zip` to `data/` in this private repository.
- Streamlit automatically extracts it to the instance temporary directory on startup; users no longer need to upload the ZIP on each visit.
- The extracted copy is ephemeral and is rebuilt from the committed ZIP after a fresh runtime. Keep the repository private and never include API keys or user data in the archive.

## 설정
- `OPENAI_API_KEY`, `ODSAY_API_KEY` 등은 환경변수 또는 Streamlit Secrets에 저장합니다.
- `DDEONAJA_DATA_DIR`에 Colab에서 내보낸 `travel_data` 디렉터리 경로를 지정합니다.
- `DDEONAJA_CHAT_MODEL`로 재랭킹에 사용할 OpenAI 모델을 지정할 수 있습니다.
- API 키, `.streamlit/secrets.toml`, 대용량 원본 데이터 및 ChromaDB 파일은 Git에 커밋하지 않습니다.

## 프로젝트 구조
- `app.py`: Streamlit 진입점
- `backend/`: 프레임워크와 분리된 데이터·알고리즘·API 로직
- `components/`: 재사용 가능한 UI 컴포넌트
- `data/`: 로컬/배포 환경에서 별도로 공급하는 데이터(기본적으로 Git 제외)
- `tests/`: 백엔드 단위 테스트
