# Munich background scan, 28 Nov 2026

Photos collected by the background scanner (`pipeline/tile_worker.py`) for Munich places **without** a wheelchair rating in OSM. The first 135 map tiles were scanned, highest priority first (most unrated kindergartens, schools and doctors). Exported from the scanner database with `pipeline/scanner_review.py`. The selection rules are in [docs/image-selection.md](../../docs/image-selection.md).

| | |
|---|---|
| Unrated places in the scanned tiles | 2,120 |
| With at least one photo (`vlm_input_manifest.json`) | 1,358 |
| Without a usable photo (`pois_without_imagery.json`, volunteer tasks) | 762 |
| Photos (`images/`) | 4,048: Google Street View 2,150, Mapillary 1,731, Panoramax 165, Wikimedia 2 |

- **`vlm_input_manifest.json`** is the input for the vision model, in the same format as `data/vlm_ready/`. Image paths are relative to this folder. There are no ratings here: these places are unrated.
- **`review.html`** shows every place with its photos. **`map.html`** shows the scanned tiles and every place.

Run the model on it:

```bash
python vision/triage.py data/munich_scan/vlm_input_manifest.json --out data/vision/munich_scan.json
python ui/scripts/build_results.py data/munich_scan data/vision/munich_scan_predictions.jsonl --out ui/public/data
```

Licences: Mapillary and Panoramax photos are CC BY-SA 4.0 (credit in each candidate's `creator_username` and `page_url`). Google Street View photos (`provider: "google"`) are not open data. Never send a rating based on them to OpenStreetMap; `pipeline/export_osm.py` blocks this by default.
