"""Open-Meteo weather lookup and activity suggestions ported from Colab Cells 44-48."""
from __future__ import annotations
from datetime import date
import requests

WEATHER_CODES={
    0:"맑음",1:"대체로 맑음",2:"부분적으로 흐림",3:"흐림",
    45:"안개",48:"착빙 안개",51:"약한 이슬비",53:"이슬비",55:"강한 이슬비",
    61:"약한 비",63:"비",65:"강한 비",71:"약한 눈",73:"눈",75:"강한 눈",
    80:"소나기",81:"강한 소나기",82:"매우 강한 소나기",95:"뇌우",96:"우박 동반 뇌우",99:"강한 우박 동반 뇌우",
}

def weather_request(latitude:float,longitude:float,start_date:str,end_date:str):
    start=date.fromisoformat(start_date); end=date.fromisoformat(end_date)
    if end<start: raise ValueError("날씨 조회 종료일은 시작일보다 빠를 수 없습니다.")
    params={"latitude":latitude,"longitude":longitude,"daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone":"Asia/Seoul","start_date":start.isoformat(),"end_date":end.isoformat()}
    response=requests.get("https://api.open-meteo.com/v1/forecast",params=params,timeout=20)
    response.raise_for_status()
    payload=response.json(); daily=payload.get("daily",{})
    dates=daily.get("time",[])
    result=[]
    for i,day in enumerate(dates):
        code=(daily.get("weather_code") or [None]*len(dates))[i]
        result.append({"date":day,"weather_code":code,"weather":WEATHER_CODES.get(code,"정보 없음"),
          "temp_max":(daily.get("temperature_2m_max") or [None]*len(dates))[i],
          "temp_min":(daily.get("temperature_2m_min") or [None]*len(dates))[i],
          "precipitation_probability":(daily.get("precipitation_probability_max") or [None]*len(dates))[i]})
    return result

def recommend_activity_type(weather:dict):
    code=weather.get("weather_code")
    if code in {0,1,2}: return "야외 관광·해변 산책·전망대"
    if code in {3,45,48}: return "실내 전시·박물관·문화시설"
    if code is not None and (51<=code<=67 or 80<=code<=82 or code>=95): return "실내 관광·카페·박물관"
    if code is not None and 71<=code<=77: return "실내 관광 또는 안전한 설경 관람"
    return "날씨 정보 확인 후 일정 조정"
