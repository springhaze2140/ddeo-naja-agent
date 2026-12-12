"""Load the exported project data directory without network access."""
from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Any


def get_data_dir() -> Path:
    configured = os.getenv("DDEONAJA_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path(__file__).resolve().parents[1] / "data").resolve()


def load_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise FileNotFoundError(f"Data file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_destination_registry(data_dir: Path | None = None) -> list[dict]:
    root = data_dir or get_data_dir()
    return load_json(root / "destination_registry.json")


def load_region_tour_data(destination_id: str, data_dir: Path | None = None) -> list[dict]:
    root = data_dir or get_data_dir()
    path = root / "regions" / f"{destination_id}_tour_data.json"
    return load_json(path)


def load_price_data(data_dir: Path | None = None) -> dict:
    root = data_dir or get_data_dir()
    return {
        "food": load_json(root / "good_price_food.json"),
        "stay": load_json(root / "good_price_stay.json"),
    }


def data_inventory(data_dir: Path | None = None) -> dict:
    root = data_dir or get_data_dir()
    if not root.exists():
        return {"available": False, "path": str(root), "files": []}
    files = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    return {"available": True, "path": str(root), "file_count": len(files), "files": files}
