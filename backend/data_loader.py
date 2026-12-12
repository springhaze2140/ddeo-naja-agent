"""Load and validate the exported Colab travel_data bundle.

Expected archive layout: travel_data/<files and subfolders>, as produced by
Cell 231. No API calls are made by this module.
"""
from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


CORE_JSON_FILES = (
    "good_price_food.json",
    "good_price_stay.json",
    "national_region_codes.json",
    "destination_registry.json",
    "destination_profiles.json",
    "destination_profile_inputs.json",
    "destination_embeddings.json",
    "tour_detail_cache.json",
    "tour_room_cache.json",
    "regional_room_records.json",
    "city_transport_index.json",
    "transport_schedule_cache.json",
    "transport_route_index.json",
    "local_route_cache.json",
)

OPTIONAL_JSON_FILES = (
    "gangneung_places_v2.json",
    "gangneung_embeddings_v2.json",
)

CHECKPOINT_RELATIVE_PATH = Path("checkpoints") / "discovery_checkpoint.json"


def get_data_dir() -> Path:
    """Resolve the data directory; set DDEONAJA_DATA_DIR in deployment."""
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


def _archive_member_is_safe(name: str) -> bool:
    """Reject absolute paths and traversal entries before extracting ZIPs."""
    member = PurePosixPath(name)
    return not member.is_absolute() and ".." not in member.parts


def extract_travel_data_archive(
    archive_path: str | Path,
    destination: str | Path | None = None,
    *,
    overwrite: bool = False,
) -> Path:
    """Safely extract Cell 231 ZIP into a data directory.

    The Colab backup stores files beneath a top-level 'travel_data/' folder.
    Extraction is idempotent by default and never overwrites existing files.
    """
    archive_path = Path(archive_path).expanduser().resolve()
    target = Path(destination or get_data_dir()).expanduser().resolve()
    if not archive_path.is_file():
        raise FileNotFoundError(f"Backup ZIP not found: {archive_path}")

    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as archive:
        members = archive.infolist()
        bad = [m.filename for m in members if not _archive_member_is_safe(m.filename)]
        if bad:
            raise ValueError(f"Unsafe ZIP paths detected: {bad[:5]}")

        expected_prefix = "travel_data/"
        data_members = [m for m in members if not m.is_dir() and m.filename.startswith(expected_prefix)]
        if not data_members:
            raise ValueError("ZIP does not contain the expected travel_data/ directory.")

        for member in data_members:
            relative = PurePosixPath(member.filename).relative_to("travel_data")
            output = (target / Path(*relative.parts)).resolve()
            if target not in output.parents and output != target:
                raise ValueError(f"Unsafe extraction target: {member.filename}")
            if output.exists() and not overwrite:
                continue
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member, "r") as source, output.open("wb") as dest:
                dest.write(source.read())

    return target


def validate_data_directory(data_dir: str | Path | None = None) -> dict:
    """Validate the actual file contract recorded in Colab Cells 193/231/232."""
    root = Path(data_dir or get_data_dir()).expanduser().resolve()
    missing = [name for name in CORE_JSON_FILES if not (root / name).is_file()]
    region_dir = root / "regions"
    region_files = sorted(region_dir.glob("*_tour_data.json")) if region_dir.exists() else []
    chroma_dir = root / "chroma_db"
    chroma_files = [p for p in chroma_dir.rglob("*") if p.is_file()] if chroma_dir.exists() else []

    invalid_json = []
    for name in CORE_JSON_FILES + OPTIONAL_JSON_FILES:
        path = root / name
        if path.is_file():
            try:
                with path.open("r", encoding="utf-8") as f:
                    json.load(f)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                invalid_json.append({"file": name, "error": type(exc).__name__})

    registry = load_json(root / "destination_registry.json", default=[])
    region_ids = {p.name.removesuffix("_tour_data.json") for p in region_files}
    registry_ids = {str(x.get("destination_id")) for x in registry}
    # Partial regional coverage is allowed; missing city files are reported as warnings.
    missing_regions = sorted(registry_ids - region_ids)

    return {
        "available": root.is_dir(),
        "data_dir": str(root),
        "core_file_count": len(CORE_JSON_FILES) - len(missing),
        "core_file_total": len(CORE_JSON_FILES),
        "missing_files": missing,
        "region_file_count": len(region_files),
        "registry_count": len(registry),
        "missing_region_data": missing_regions,
        "chroma_file_count": len(chroma_files),
        "chroma_available": bool(chroma_files),
        "invalid_json": invalid_json,
        "valid": (
            root.is_dir()
            and not missing
            and bool(region_files)
            and bool(chroma_files)
            and not invalid_json
        ),
    }


def load_destination_registry(data_dir: str | Path | None = None) -> list[dict]:
    root = Path(data_dir or get_data_dir())
    return load_json(root / "destination_registry.json")


def load_region_tour_data(destination_id: str, data_dir: str | Path | None = None) -> list[dict]:
    root = Path(data_dir or get_data_dir())
    path = root / "regions" / f"{destination_id}_tour_data.json"
    return load_json(path)


def load_price_data(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    return {
        "food": load_json(root / "good_price_food.json"),
        "stay": load_json(root / "good_price_stay.json"),
    }


def load_destination_profiles(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    cached = load_json(root / "destination_profiles.json")
    # Colab saves a cache wrapper: {destination_id: {signature, profile}}.
    return {
        destination_id: value.get("profile", value)
        for destination_id, value in cached.items()
    }


def load_destination_profile_inputs(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    return load_json(root / "destination_profile_inputs.json")


def load_destination_embeddings(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    payload = load_json(root / "destination_embeddings.json")
    if not isinstance(payload, dict) or "records" not in payload:
        raise ValueError("Unexpected destination_embeddings.json structure.")
    return payload


def load_room_and_transport_data(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    return {
        "rooms": load_json(root / "regional_room_records.json"),
        "room_cache": load_json(root / "tour_room_cache.json", default={}),
        "city_transport": load_json(root / "city_transport_index.json"),
        "transport_schedule_cache": load_json(root / "transport_schedule_cache.json", default={}),
        "transport_route_index": load_json(root / "transport_route_index.json", default={}),
    }


def load_route_cache(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    return load_json(root / "local_route_cache.json", default={})


def load_checkpoint(data_dir: str | Path | None = None) -> dict:
    """Development checkpoint only; not required for production user sessions."""
    root = Path(data_dir or get_data_dir())
    return load_json(root / CHECKPOINT_RELATIVE_PATH)


def open_tour_collection(data_dir: str | Path | None = None,
                         collection_name: str = "domestic_tour_places"):
    """Open the persistent Chroma collection created in Colab Cell 138."""
    import chromadb
    root = Path(data_dir or get_data_dir())
    path = root / "chroma_db"
    if not path.is_dir():
        raise FileNotFoundError(f"ChromaDB directory not found: {path}")
    client = chromadb.PersistentClient(path=str(path))
    return client.get_collection(collection_name)


def load_application_data(data_dir: str | Path | None = None,
                          *, include_checkpoint: bool = False) -> dict:
    """Load all static datasets required by the web app and validate them."""
    root = Path(data_dir or get_data_dir())
    report = validate_data_directory(root)
    if not report["valid"]:
        raise RuntimeError(f"Travel data validation failed: {report}")

    registry = load_destination_registry(root)
    available_region_ids = {
        p.name.removesuffix("_tour_data.json")
        for p in (root / "regions").glob("*_tour_data.json")
    }
    regional = {
        str(destination["destination_id"]): load_region_tour_data(
            str(destination["destination_id"]), root
        )
        for destination in registry
        if str(destination["destination_id"]) in available_region_ids
    }
    profiles = load_destination_profiles(root)
    inputs = load_destination_profile_inputs(root)
    embeddings = load_destination_embeddings(root)
    prices = load_price_data(root)
    rooms_transport = load_room_and_transport_data(root)

    result = {
        "data_dir": root,
        "registry": registry,
        "regional_tour_data": regional,
        "destination_profiles": profiles,
        "destination_profile_inputs": inputs,
        "destination_embeddings": embeddings,
        "food_price_data": prices["food"],
        "stay_price_data": prices["stay"],
        "regional_room_records": rooms_transport["rooms"],
        **rooms_transport,
        "tour_detail_cache": load_json(root / "tour_detail_cache.json", default={}),
        "local_route_cache": load_route_cache(root),
        "regional_summary": load_json(root / "regional_summary.json", default=[]),
        "tour_collection": open_tour_collection(root),
        "validation": report,
    }
    if include_checkpoint:
        result["checkpoint"] = load_checkpoint(root)
    return result


def data_inventory(data_dir: str | Path | None = None) -> dict:
    root = Path(data_dir or get_data_dir())
    if not root.exists():
        return {"available": False, "path": str(root), "file_count": 0, "files": []}
    files = sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file()
    )
    return {
        "available": True,
        "path": str(root),
        "file_count": len(files),
        "files": files,
        "size_bytes": sum((root / name).stat().st_size for name in files),
    }


def restore_bundled_travel_data(archive_path: str | Path,
                                destination: str | Path | None = None) -> dict:
    """Extract the repository-bundled ZIP once per server filesystem and validate it."""
    archive = Path(archive_path).expanduser().resolve()
    if not archive.is_file():
        return {"available": False, "reason": "bundled archive not found", "data_dir": None}
    target = Path(destination or (Path("/tmp") / "ddeo_naja_travel_data")).resolve()
    report = validate_data_directory(target) if target.is_dir() else {"valid": False}
    if not report.get("valid"):
        extract_travel_data_archive(archive, target, overwrite=True)
        report = validate_data_directory(target)
    return {"available": bool(report.get("valid")), "data_dir": str(target), "validation": report}
