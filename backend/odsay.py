"""Server-side ODsay client. Keep the key in deployment secrets, never in source."""
from __future__ import annotations
import os
import requests


class OdsayError(RuntimeError):
    pass


def search_public_transport_path(start_lon: float, start_lat: float,
                                 end_lon: float, end_lat: float,
                                 api_key: str | None = None) -> dict | None:
    key = api_key or os.getenv("ODSAY_API_KEY")
    if not key:
        raise OdsayError("ODSAY_API_KEY is not configured")
    params = {
        "apiKey": key.strip(),
        "SX": float(start_lon), "SY": float(start_lat),
        "EX": float(end_lon), "EY": float(end_lat),
    }
    try:
        response = requests.get(
            "https://api.odsay.com/v1/api/searchPubTransPathT",
            params=params, timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise OdsayError(f"ODsay network request failed: {type(exc).__name__}") from exc
    except ValueError as exc:
        raise OdsayError("ODsay returned invalid JSON") from exc
    if "error" in payload:
        raise OdsayError(f"ODsay API error: {payload['error']}")
    return payload.get("result")
