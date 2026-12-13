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


## Administrator data refresh pipeline (Colab notebook migration)

The notebook's collection steps are now available as an administrator CLI, not as a public Streamlit action. The pipeline reads credentials from environment variables / Streamlit Secrets and writes refreshed JSON, profile, embedding, and ChromaDB artifacts into the data directory.

Required environment variables:
- `TOUR_API_KEY`
- `OPENAI_API_KEY`
- `DDEONAJA_CHAT_MODEL` (defaults to the project chat model)
- `DDEONAJA_EMBEDDING_MODEL` (defaults to `text-embedding-3-large`)

Run from the repository root:

```bash
python -m scripts.refresh_travel_data --good-price-csv "/path/to/행정안전부_착한가격업소 현황.csv"
```

Optional flags:
- `--data-dir /path/to/travel_data`
- `--use-region-cache` (reuse existing regional TourAPI JSON)
- `--skip-details`
- `--skip-profiles`
- `--skip-embeddings`

The job:
1. Converts the Ministry CSV into food and accommodation JSON records.
2. Refreshes national legal-dong codes and the eight supported destination registry entries.
3. Collects multi-subregion TourAPI place records, merges by content ID, fetches/caches common detail descriptions, and normalizes place records.
4. Generates destination profile JSON from collected evidence, reusing profile cache entries when their evidence signature is unchanged.
5. Generates incremental place embeddings and syncs the attraction ChromaDB collection.
6. Generates separate destination-profile embeddings for city discovery.

Important: this command makes external API calls and can incur API quota / OpenAI usage. Run it manually as an administrator, not during normal visitor page loads. Inspect `pipeline_report.json` and run `python -m compileall backend scripts` plus the test suite before publishing the refreshed dataset. Existing room and TAGO cache artifacts should be retained when their corresponding refresh source is unavailable; the CLI does not promise live availability or reservation prices.


## Repository CSV path and TAGO schedule refresh

The repository-root file `행정안전부_착한가격업소 현황_20260930.csv` is now the default input for the administrator CLI. From the repository root:

```bash
python -m scripts.refresh_travel_data
```

To additionally collect TAGO schedules for a specific round trip (which makes external API calls across the configured station/terminal pairs):

```bash
python -m scripts.refresh_travel_data \
  --transport-departure-date 2026-12-20 \
  --transport-return-date 2026-12-21 \
  --transport-origin-city 서울
```

TAGO facility-index collection is enabled by default. Schedule collection is opt-in because its API volume depends on the number of station/terminal combinations and the requested dates. The collector follows the notebook's 0.2-second shared request throttle, three-worker limit, pagination, positive/empty cache TTLs, duplicate-request coalescing, and route-history index. When a requested future date has no schedules, today's schedules may be displayed separately as non-bookable reference fares; they are never mixed into actual travel-date options or cart selection.

The CLI writes to `data/refreshed/` by default so the production ZIP is not overwritten automatically. Inspect the report, validate all datasets, then package and publish the refreshed data deliberately.


## Gangneung-only live TourAPI smoke test

The repository-root Ministry CSV is not needed for this test. It checks only the TourAPI legal-region lookup for Gangwon/Gangneung, Gangneung area-based place records, and up to five detailCommon records. It does not collect the other seven destinations, create embeddings/ChromaDB, or call TAGO.

Run with the TourAPI key available as `TOUR_API_KEY`:

```bash
python -m scripts.test_gangneung_tour_api
```

Defaults use today's date and tomorrow as the trip dates (currently 2026-12-13 to 2026-12-14). The dates are recorded in the report; TourAPI's regional place catalogue itself is not date-specific. Output is isolated under `data/refreshed/tour_api_smoke_test/`.

TAGO train/bus schedules are deliberately not pre-collected or persisted. The user-facing round-trip search calls TAGO for the requested city pair and dates each time, with only a bounded number of route pairs per search.
