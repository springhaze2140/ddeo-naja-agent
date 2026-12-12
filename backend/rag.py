"""RAG retrieval and evidence-grounded attraction reranking."""
from __future__ import annotations
import json
import os
import re
from pathlib import Path
from typing import Any

from .config import require_secret

EMBEDDING_MODEL = os.getenv("DDEONAJA_EMBEDDING_MODEL", "text-embedding-3-large")
CHAT_MODEL = os.getenv("DDEONAJA_CHAT_MODEL", "gpt-6.1-terra")

RERANK_SYSTEM_PROMPT = """
너는 국내 여행 예산 최적화 서비스의 관광지 평가 전문가이다.
사용자의 여행 선호도와 제공된 관광지 소개문을 비교하여 각 관광지의 실제 추천 적합도를 평가하라.

평가 기준:
1. 여행 감성 적합도: 0~50점
2. 관광 활동 적합도: 0~30점
3. 방문 목적 적합도: 0~20점

평가 원칙:
- 제공된 관광지 소개문을 근거로 평가한다.
- 소개문에 없는 시설, 가격, 운영시간 등을 만들어내지 않는다.
- 단순한 키워드 일치보다 실제 방문 목적을 고려한다.
- 정보가 부족하면 그 불확실성을 추천 이유에 명시한다.
- 입력된 모든 관광지를 각각 한 번씩 평가하고 입력에 없는 관광지는 추가하지 않는다.

반드시 다음 구조의 JSON 객체만 반환한다:
{"evaluations":[{"id":"입력된 관광지 ID","mood_score":0,"activity_score":0,"purpose_score":0,"reason":"공식 소개문에 근거한 평가 이유"}]}
"""


def _openai_client():
    from openai import OpenAI
    return OpenAI(api_key=require_secret("OPENAI_API_KEY"), timeout=30.0, max_retries=2)


def embed_texts(texts: list[str], model: str = EMBEDDING_MODEL) -> list[list[float]]:
    if not texts:
        return []
    response = _openai_client().embeddings.create(model=model, input=texts)
    return [item.embedding for item in response.data]


def open_tour_collection(data_dir: str | Path, collection_name: str = "domestic_tour_places"):
    import chromadb
    path = Path(data_dir) / "chroma_db"
    if not path.exists():
        raise FileNotFoundError(f"ChromaDB directory not found: {path}")
    client = chromadb.PersistentClient(path=str(path))
    return client.get_collection(collection_name)


def search_tour_places(collection, query: str, top_k: int = 5,
                       city: str | None = None) -> list[dict]:
    if not query.strip():
        return []
    vector = embed_texts([query])[0]
    params: dict[str, Any] = {
        "query_embeddings": [vector],
        "n_results": max(1, top_k),
        "include": ["documents", "metadatas", "distances"],
    }
    if city:
        params["where"] = {"city": city}
    result = collection.query(**params)
    rows = []
    if not result.get("ids") or not result["ids"][0]:
        return rows
    for cid, document, metadata, distance in zip(
        result["ids"][0], result["documents"][0],
        result["metadatas"][0], result["distances"][0]
    ):
        rows.append({
            "id": cid,
            "name": metadata.get("name", ""),
            "city": metadata.get("city", ""),
            "type": metadata.get("type", ""),
            "similarity": float(1 - distance),
            "document": document,
            "metadata": metadata,
        })
    return rows


def rerank_tour_places(user_preference: str, candidates: list[dict],
                       top_k: int = 5, model: str = CHAT_MODEL) -> list[dict]:
    if not candidates:
        return []
    client = _openai_client()
    payload = {
        "user_preference": user_preference,
        "candidates": [
            {"id": p["id"], "name": p["name"], "document": p["document"]}
            for p in candidates
        ],
    }
    response = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": RERANK_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    )
    parsed = json.loads(response.choices[0].message.content or "{}")
    index = {p["id"]: p for p in candidates}
    scores = {"mood_score": 50, "activity_score": 30, "purpose_score": 20}
    ranked, seen = [], set()
    for evaluation in parsed.get("evaluations", []):
        cid = evaluation.get("id")
        if cid not in index or cid in seen:
            continue
        valid = all(
            isinstance(evaluation.get(k), (int, float))
            and not isinstance(evaluation.get(k), bool)
            and 0 <= evaluation[k] <= limit
            for k, limit in scores.items()
        )
        reason = evaluation.get("reason")
        if not valid or not isinstance(reason, str) or not reason.strip():
            continue
        item = dict(index[cid])
        item.update({k: evaluation[k] for k in scores})
        item["llm_score"] = sum(evaluation[k] for k in scores)
        item["recommendation_reason"] = reason
        ranked.append(item)
        seen.add(cid)
    if seen != set(index):
        raise RuntimeError("Reranking response omitted or invalidated one or more candidates.")
    ranked.sort(key=lambda x: (x["llm_score"], x["similarity"]), reverse=True)
    return ranked[:top_k]
