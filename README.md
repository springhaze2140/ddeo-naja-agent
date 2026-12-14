# 떠나자 (Ddeo-Naja)

Website supporting college students' spontaneous-travel-desire

## Main Function of this site
- Recommend travel sites based on the users' travel budget and preference
- Provide integrated transportation / accomodation / restaurants and cafe / tour spots data 
- Optimize travel routes using ODsay API and brute force algorithm
- Offer budget-saving alternatives considering user preference

## Backend Module
- `backend/cart.py`: Travel cart and budget calucation
- `backend/knapsack.py`: 0/1 Knapsack 및 음식 메뉴 후보 생성 이식
- `backend/graph.py`: directed graph, Dijkstra, Optimize travel routes, calcuate transportation fee
- `backend/odsay.py`: call ODsay API
- `backend/rag.py`: ChromaDB search, OpenAI Embedding, reranking traveling sites recommendation by LLM
- `backend/data_loader.py`: JSON data loader

## Bundled dataset deployment
- Upload the approved `travel_agent_final_20261213_014604.zip` to `data/` in this private repository.
- Streamlit automatically extracts it to the instance temporary directory on startup; users have no need to upload the ZIP on each visit.

## 프로젝트 구조
- `app.py`: Streamlit 진입점
- `backend/`: 프레임워크와 분리된 데이터·알고리즘·API 로직
- `components/`: 재사용 가능한 UI 컴포넌트
- `data/`: 로컬/배포 환경에서 별도로 공급하는 데이터(기본적으로 Git 제외)
- `tests/`: 백엔드 단위 테스트
