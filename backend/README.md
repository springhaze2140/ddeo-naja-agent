# Backend migration notes

This package contains framework-independent logic migrated from the Colab prototype.

## Migrated modules
- `cart.py`: cart CRUD and budget totals.
- `knapsack.py`: 0/1 Knapsack and food candidate builder.
- `graph.py`: directed graph utilities, Dijkstra, fixed-start permutation route search, itinerary fare calculation.
- `data_loader.py`: local JSON data loading and inventory.
- `odsay.py`: server-side ODsay request wrapper.

## Data
Set `DDEONAJA_DATA_DIR` to the directory containing the exported `travel_data/` contents. The data directory is intentionally excluded from Git. Do not commit API keys, ChromaDB persistence files, user records, or raw datasets.

## Important behavior
- Graph edges are directed.
- Walking edges are straight-line-distance estimates, not verified pedestrian routes.
- Visit-order search fixes the start vertex and evaluates permutations of the remaining selected attractions; it is not a general TSP cycle solver.
- ODsay keys must be provided by the server environment or Streamlit secrets. Never put keys in source control.
- The original Colab prototype uses global indexes and runtime state; UI-specific and data-specific functions still need to be adapted before full feature parity.
