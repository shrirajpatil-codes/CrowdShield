# CrowdShield — Module 2 Hand-Off & Integration Guide

**Module:** Heat Monitoring & Environmental Risk Analysis (Software-Only Prototype)  
**Files:** `heat_analysis.py`, `heat_analysis_demo.py`, `sample_heat_data.csv`, `test_heat_analysis.py`, `requirements.txt` (updated, preserving existing deps)  
**Unmodified completed modules:** `app.py` (Module 4), `crowd_detection.py` & `crowd_detection_demo.py` (Module 1)

---

## 1. Windows Setup & Run Guide (PowerShell)

```powershell
# Check Python version
python --version

# Reuse existing venv if present; otherwise create it once
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install dependencies (full repo)
python -m pip install --upgrade pip
pip install -r requirements.txt

# Or install only Module 2 dependencies for lightweight testing
pip install streamlit pandas numpy plotly requests

# Run standalone Module 2 demo
streamlit run heat_analysis_demo.py

# Run automated acceptance test suite
python -m unittest test_heat_analysis.py -v
```

---

## 2. Source Notes & Data Provenance

### Bundled sample CSV (`sample_heat_data.csv`)
| Field | Details |
| --- | --- |
| Provider / Source | `CrowdShield Synthetic Prototype Sample` |
| URL | Local bundled sample (`sample_heat_data.csv`) |
| Data type | `synthetic` (NOT live venue readings, NOT downloaded observations) |
| Coordinates | `16.7050, 74.2433` (Kolhapur demo reference point) |
| Period | `2026-04-01T00:00:00+05:30` to `2026-04-01T23:00:00+05:30` (24 hourly steps × 3 zones = 72 rows) |
| Timezone | `+05:30` (`Asia/Kolkata`) |
| Units | `temperature_c` (°C), `relative_humidity_pct` (%) |
| Zone mapping | Shared regional feed mapped identically to `Z1` (`Main Entrance`), `Z2` (`Central Passage`), `Z3` (`Stage Front`) — no invented zone-specific variations |
| WBGT | Not supplied (`wbgt_c` omitted → reported as `Not available`) |
| Licence / Terms | Internal CrowdShield prototype sample data |

### Optional Live API Fetch (`Open-Meteo Historical Weather API`)
| Field | Details |
| --- | --- |
| Endpoint | `https://archive-api.open-meteo.com/v1/archive` |
| Variables | `temperature_2m` (°C), `relative_humidity_2m` (%), `apparent_temperature` (°C), `wind_speed_10m` (m/s) |
| Data type | `historical_reanalysis` (ERA5 regional grid cell — NOT live venue sensors) |
| Metadata saved | `request_url`, `retrieved_at` (UTC ISO 8601), `latitude`, `longitude`, `timezone`, `period`, `units`, `licence` |
| Licence / Attribution | Weather data by Open-Meteo.com (CC BY 4.0) |

---

## 3. Output Schema & Module 3 / Module 4 Integration

`heat_analysis.process_heat_data(...)` returns a strict JSON-serialisable dictionary:

```json
{
  "source": "CrowdShield Synthetic Prototype Sample",
  "data_type": "synthetic",
  "location": {"name": "sample_heat_data.csv", "latitude": 16.705, "longitude": 74.2433},
  "retrieved_at": "2026-12-29T00:00:00+00:00",
  "timezone": "UTC+05:30",
  "is_live_sensor": false,
  "limitations": ["..."],
  "status_config": {
    "metric": "heat_index_c",
    "unit": "degC",
    "amber_min_c": 32.0,
    "red_min_c": 39.0,
    "label": "Illustrative project bands (not official safety limits)"
  },
  "zone_results": [
    {
      "zone_id": "Z1",
      "zone_name": "Main Entrance",
      "timestamp": "2026-04-01T23:00:00+05:30",
      "temperature_c": 25.2,
      "relative_humidity_pct": 75.0,
      "wind_speed_ms": null,
      "apparent_temperature_c": null,
      "solar_radiation": null,
      "heat_index_c": null,
      "wbgt_c": null,
      "wbgt_available": false,
      "wbgt_note": "Not available (never calculated from temperature and RH alone).",
      "heat_status": "Unavailable",
      "method": "Heat Index not applicable (below NWS 80 F / 26.7 C threshold)",
      "source": "CrowdShield Synthetic Prototype Sample",
      "data_type": "synthetic",
      "shared_regional_feed": true,
      "summary": { "...": "..." }
    }
  ],
  "history": ["..."],
  "data_quality": {
    "is_valid": true,
    "row_count": 72,
    "cleaned_row_count": 72,
    "missing_rows": 0,
    "duplicate_timestamps": 0,
    "duplicate_zone_timestamps": 0,
    "duplicates_dropped": 0,
    "timezone_status": "timezone_aware",
    "time_range": {"start": "...", "end": "..."},
    "shared_regional_feed": true,
    "wbgt_supplied": false,
    "errors": [],
    "warnings": ["..."],
    "cleaning_notes": ["..."]
  }
}
```

### Connecting Module 1 + Module 2 for Module 3 & Module 4 (`app.py`)
Both modules expose a `to_dashboard_data()` helper returning non-overlapping fields:
- `crowd_detection.to_dashboard_data(crowd_result)["zones"]` → `{zone_id, zone_name, people_count, area_sqm}`
- `heat_analysis.to_dashboard_data(heat_result)["zones"]` → `{zone_id, zone_name, temperature, humidity, heat_risk}` (translates `"Unavailable"` → `"Unknown"` to match `app.py`)
- Module 3 merges both by `zone_id` and calculates `combined_risk` (Module 2 intentionally does NOT calculate `combined_risk`).

---

## 4. Testing & Acceptance Checklist

| Test | Pass condition | Automated test |
| --- | --- | --- |
| Valid CSV | Loads and preview shows expected records | `test_valid_sample_csv` |
| Missing column | Clear error names missing required field | `test_missing_required_column` |
| Bad timestamp | Flagged; no invented dates | `test_bad_timestamp_flagged_without_invented_dates` |
| Humidity range | Values outside 0–100 flagged & excluded from HI | `test_humidity_out_of_range_flagged_and_excluded_from_hi` |
| Missing data | Reported; no fabricated values | `test_missing_data_reported_never_filled` |
| Duplicates | Reported and handling documented | `test_duplicates_and_chronological_order` |
| Timezone | Preserved or conversion documented | `test_timezone_naive_warning_and_explicit_conversion` |
| Heat Index | Computed only where NOAA/NWS method applies | `test_noaa_nws_heat_index_applicability_and_adjustments` |
| WBGT | Never generated from temp/RH alone; preserved if supplied | `test_wbgt_never_fabricated_and_preserved_when_supplied` |
| Status bands | Configured boundaries tested | `test_status_band_boundaries` |
| Charts | Trends match source records and units (Plotly UI) | Manual verify in `streamlit run heat_analysis_demo.py` |
| Zone mapping | Uses actual zone IDs; discloses shared feed | `test_valid_sample_csv` |
| Export | Cleaned CSV, summary CSV & JSON downloadable | `test_exports_and_dashboard_bridge` |
| Stability | Runs without changing existing modules | `git status` confirms Modules 1 & 4 untouched |

---

## 5. Known Limitations & Cautions
- **Regional grid resolution:** Historical reanalysis (e.g., ERA5 / Open-Meteo) represents a grid cell and hour, not the exact event venue.
- **Indoor / microclimate mismatch:** Outdoor regional weather does not capture covered queues, indoor halls, direct sunlight, or local shade.
- **No venue sensors:** This software-only prototype has no physical IoT sensors or live weather-station links.
- **Heat Index vs WBGT:** NOAA/NWS Heat Index estimates apparent heat in shade with light wind; it is NOT WBGT and must never replace WBGT.
- **Illustrative bands:** Green/Amber/Red thresholds in `DEFAULT_STATUS_CONFIG` are configurable demo bands, not official medical, occupational, or public-safety limits.
- **Missing data:** Missing/invalid values are reported and preserved rather than silently filled.

---

## 6. Troubleshooting
- **`ModuleNotFoundError: No module named 'streamlit'` or `'plotly'`**: Activate your venv (`.\venv\Scripts\Activate.ps1`) and run `pip install -r requirements.txt`.
- **ExecutionPolicy error activating venv on PowerShell**: Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then re-run `.\venv\Scripts\Activate.ps1`.
- **Open-Meteo API request fails**: Verify internet access, coordinates (`lat` in `[-90, 90]`, `lon` in `[-180, 180]`), and date range (`start_date <= end_date` and in the past for the Archive API).
- **Heat Index shows `Not applicable`**: Normal when `temperature_c < 26.7 °C (80 °F)`, when the Steadman screening average `< 80 °F`, or when `relative_humidity_pct` is invalid/missing.

---

## 7. Git Commands (Intended Files Only)

```powershell
git status
git add heat_analysis.py heat_analysis_demo.py requirements.txt sample_heat_data.csv test_heat_analysis.py MODULE2_HANDOFF.md .gitignore
git commit -m "Add heat monitoring and environmental analysis module"
git push
```

*(Note: After launching `streamlit run heat_analysis_demo.py`, capture a screenshot showing quality checks, metrics, charts, and zone summary for your team hand-off submission.)*

---

## 8. Reference Links
- Open-Meteo Historical Weather API: https://open-meteo.com/en/docs/historical-weather-api
- NOAA NCEI Global Hourly: https://www.ncei.noaa.gov/products/land-based-station/global-hourly
- Copernicus ERA5 Overview: https://climate.copernicus.eu/climate-reanalysis
- US National Weather Service Heat Index Equation: https://www.wpc.ncep.noaa.gov/html/heatindex_equation.shtml
- WBGT-ERA5 dataset on Zenodo: https://zenodo.org/search?q=WBGT-ERA5
