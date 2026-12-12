"""Streamlit wrapper for browser-side ODsay Web Key requests."""
from pathlib import Path
import streamlit.components.v1 as components

_component = components.declare_component(
    "ddeo_naja_odsay_web",
    path=str(Path(__file__).parent / "odsay_web"),
)

def odsay_web_route_component(api_key, vertices, request_id, key="odsay_web_route"):
    return _component(api_key=api_key, vertices=vertices, request_id=request_id,
                      button_label="선택 관광지 경로 조회", default=None, key=key)
