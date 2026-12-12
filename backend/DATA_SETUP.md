# Importing the Colab data backup

The final Colab backup (Cell 231) writes a ZIP whose project files live under
`travel_data/`. Keep that ZIP outside GitHub because it contains large
datasets and a persistent ChromaDB database.

## 1. Put the ZIP on the server

For local development, extract the ZIP to a directory outside the repository
or into a local ignored `data/` directory. Set:

```bash
DDEONAJA_DATA_DIR=/absolute/path/to/travel_data
```

The directory must contain files such as `destination_registry.json`,
`destination_profiles.json`, `regions/`, and `chroma_db/`.

## 2. Extract using the loader

```python
from backend.data_loader import extract_travel_data_archive, validate_data_directory

data_dir = extract_travel_data_archive(
    "/path/to/travel_agent_final_YYYYMMDD_HHMMSS.zip",
    destination="/absolute/path/to/travel_data",
)
report = validate_data_directory(data_dir)
if not report["valid"]:
    raise RuntimeError(report)
```

The extractor only extracts members below the archive's `travel_data/`
folder, rejects path-traversal entries, and does not overwrite existing files
unless `overwrite=True` is explicitly passed.

## 3. Load application datasets

```python
from backend.data_loader import load_application_data

data = load_application_data(data_dir)
registry = data["registry"]
places_by_destination = data["regional_tour_data"]
profiles = data["destination_profiles"]
tour_collection = data["tour_collection"]
```

The Colab `destination_profiles.json` is a cache wrapper containing
`signature` and `profile`; the loader unwraps it for application use.

## Notes
- The checkpoint file is development state, not required for normal production
  sessions. Use `load_application_data(..., include_checkpoint=True)` only
  when restoring the Colab discovery workflow.
- ChromaDB must be opened with a compatible ChromaDB version. Validate the
  collection and document count after deployment.
- API credentials belong in Streamlit Secrets/environment variables, never
  in this ZIP or Git.
- Do not commit the ZIP, ChromaDB files, raw source data, or user travel carts.
