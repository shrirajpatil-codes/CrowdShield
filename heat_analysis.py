"""CrowdShield - Module 2: Heat Monitoring & Environmental Risk Analysis.

Reusable, UI-independent logic for loading, validating, cleaning, analysing,
and exporting environmental weather time-series data for CrowdShield.

Scope notes:
- Software-only prototype: analyses environmental heat conditions ONLY.
- Does NOT compute combined crowd-and-heat risk (that belongs to Module 3).
- Does NOT fabricate WBGT values from temperature and humidity alone.
- Does NOT perform medical diagnosis or individual heat-illness prediction.
- Does NOT label historical/reanalysis/synthetic data as live venue readings.

Public API:
  load_heat_data(source_or_file, ...) -> (pd.DataFrame, dict)
  fetch_open_meteo_historical(...)    -> (pd.DataFrame, dict)
  validate_heat_data(df)              -> dict
  clean_heat_data(df, ...)            -> pd.DataFrame
  calculate_heat_index(temp_c, rh_pct) -> dict
  classify_heat_status(value, config=None) -> str
  summarise_zone_heat(df, status_config=None) -> list[dict]
  process_heat_data(source_or_file, ...) -> dict
  to_dashboard_data(result)           -> dict
  result_to_json(result)              -> str
  clean_df_to_csv(df)                 -> str
  zone_summary_to_csv(result)         -> str
"""
from __future__ import annotations

import io
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, IO
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

try:
    import requests
except ImportError:  # pragma: no cover - optional dependency for API fetch
    requests = None

# ---------------------------------------------------------------------------
# Single configuration section: ILLUSTRATIVE prototype display bands
# ---------------------------------------------------------------------------
# IMPORTANT: These thresholds are illustrative project bands for prototype
# display ONLY. They are NOT official medical, occupational, or public-safety
# limits, and they are independent of Module 1 crowd density thresholds.
DEFAULT_STATUS_CONFIG: dict[str, Any] = {
    "metric": "heat_index_c",
    "unit": "degC",
    "amber_min_c": 32.0,   # Illustrative: Green < 32.0 C, Amber 32.0 to < 39.0 C
    "red_min_c": 39.0,     # Illustrative: Red >= 39.0 C
    "label": "Illustrative project bands (not official safety limits)",
}

REQUIRED_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "zone_id",
    "temperature_c",
    "relative_humidity_pct",
)

OPTIONAL_COLUMNS: tuple[str, ...] = (
    "zone_name",
    "latitude",
    "longitude",
    "wind_speed_ms",
    "apparent_temperature_c",
    "wbgt_c",
    "solar_radiation",
    "source",
    "data_type",
)

NUMERIC_COLUMNS: tuple[str, ...] = (
    "temperature_c",
    "relative_humidity_pct",
    "latitude",
    "longitude",
    "wind_speed_ms",
    "apparent_temperature_c",
    "wbgt_c",
    "solar_radiation",
)

KNOWN_DATA_TYPES: set[str] = {
    "historical_observation",
    "historical_reanalysis",
    "reanalysis",
    "observation",
    "forecast",
    "synthetic",
}

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

STANDARD_LIMITATIONS: list[str] = [
    "Historical reanalysis represents a regional grid cell, not an exact venue or indoor sensor reading.",
    "Outdoor weather data may not capture covered queues, indoor halls, direct sunlight, or local shade.",
    "Heat Index is an estimate for shade with light wind; it is NOT WBGT and cannot substitute for WBGT.",
    "WBGT is displayed only when supplied directly by the source; it is never derived from temperature and RH alone.",
    "Green/Amber/Red status bands are illustrative prototype bands, not official medical or public-safety limits.",
    "This module analyses environmental heat conditions only; combined crowd-and-heat risk belongs to Module 3.",
]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with trimmed, lowercased column names."""
    out = df.copy()
    out.columns = [str(c).strip().lower() for c in out.columns]
    return out


def _clean_text(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    return text if text and text.lower() not in {"nan", "none", "null"} else None


def _safe_float(value: Any, ndigits: int | None = None) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, ndigits) if ndigits is not None else num


def _to_json_safe(obj: Any) -> Any:
    """Recursively replace NaN/Inf/NaT/numpy/pandas scalars with JSON-safe values."""
    if isinstance(obj, dict):
        return {str(k): _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(v) for v in obj]
    if obj is None:
        return None
    try:
        if pd.isna(obj):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def _resolve_tz(tz_name: str | None, utc_offset_seconds: int | None = None) -> timezone | ZoneInfo:
    if tz_name:
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            pass
    if utc_offset_seconds is not None:
        return timezone(timedelta(seconds=int(utc_offset_seconds)))
    return timezone.utc


def _parse_timestamps_preserving_info(
    series: pd.Series,
    default_timezone: str | None = None,
) -> tuple[pd.Series, dict[str, Any]]:
    """Parse timestamps without inventing dates; track invalid/timezone state."""
    raw = series.copy()
    non_null_mask = raw.notna() & (raw.astype(str).str.strip() != "")
    parsed_utc = pd.to_datetime(raw, errors="coerce", utc=True, format="ISO8601")

    # Fallback for non-ISO formats (e.g., "2026-04-01 10:00:00")
    retry_mask = non_null_mask & parsed_utc.isna()
    if retry_mask.any():
        parsed_utc.loc[retry_mask] = pd.to_datetime(raw.loc[retry_mask], errors="coerce", utc=True)

    invalid_count = int((non_null_mask & parsed_utc.isna()).sum())
    invalid_examples = [str(v) for v in raw.loc[non_null_mask & parsed_utc.isna()].head(5).tolist()]

    # Detect whether raw strings carry explicit timezone offsets or Z
    tz_aware_flags: list[bool] = []
    detected_offsets: set[str] = set()
    for val in raw.loc[non_null_mask]:
        if isinstance(val, (pd.Timestamp, datetime)):
            tz_aware_flags.append(val.tzinfo is not None)
            if val.tzinfo is not None:
                detected_offsets.add(str(val.tzinfo))
        else:
            s = str(val).strip()
            try:
                dt = pd.Timestamp(s)
                tz_aware_flags.append(dt.tzinfo is not None)
                if dt.tzinfo is not None:
                    detected_offsets.add(str(dt.utcoffset()))
            except Exception:
                tz_aware_flags.append(False)

    any_aware = any(tz_aware_flags)
    all_aware = bool(tz_aware_flags) and all(tz_aware_flags)
    if not tz_aware_flags:
        tz_status = "no_timestamps"
    elif all_aware:
        tz_status = "timezone_aware"
    elif any_aware:
        tz_status = "mixed_naive_and_aware"
    else:
        tz_status = "naive_assumed_utc_or_default"

    # Convert to requested display timezone, or keep a consistent offset
    target_tz: Any = None
    note = ""
    if default_timezone:
        target_tz = _resolve_tz(default_timezone)
        if all_aware:
            note = f"Converted timezone-aware timestamps to {default_timezone}."
        elif any_aware:
            note = (
                f"Mixed naive/aware timestamps: naive values parsed as UTC then "
                f"converted to {default_timezone}."
            )
        else:
            note = (
                f"Input timestamps had no timezone; localised as {default_timezone} "
                f"(verify source timezone)."
            )
            naive = pd.to_datetime(raw, errors="coerce")
            try:
                parsed_local = naive.dt.tz_localize(target_tz, ambiguous="NaT", nonexistent="NaT")
                return parsed_local, {
                    "invalid_count": invalid_count,
                    "invalid_examples": invalid_examples,
                    "timezone_status": tz_status,
                    "detected_offsets": sorted(detected_offsets),
                    "target_timezone": default_timezone,
                    "note": note,
                }
            except Exception:
                pass
        parsed_out = parsed_utc.dt.tz_convert(target_tz)
    elif all_aware and len(detected_offsets) == 1:
        # Preserve the input's exact fixed offset when uniform
        sample_ts = pd.Timestamp(str(raw.loc[non_null_mask].iloc[0]).strip())
        target_tz = sample_ts.tzinfo
        parsed_out = parsed_utc.dt.tz_convert(target_tz)
        note = f"Preserved source timezone offset ({sample_ts.utcoffset()})."
    elif all_aware:
        parsed_out = parsed_utc
        note = "Multiple timezone offsets detected; normalised to UTC for chronological ordering."
    elif any_aware:
        parsed_out = parsed_utc
        note = "Mixed naive/aware timestamps detected; normalised to UTC (verify source timezone)."
    else:
        # Keep naive timestamps naive instead of silently claiming UTC
        parsed_out = pd.to_datetime(raw, errors="coerce")
        note = "Input timestamps have no timezone info; timezone must be confirmed before integration."

    return parsed_out, {
        "invalid_count": invalid_count,
        "invalid_examples": invalid_examples,
        "timezone_status": tz_status,
        "detected_offsets": sorted(detected_offsets),
        "target_timezone": str(target_tz) if target_tz is not None else None,
        "note": note,
    }


def _detect_shared_regional_feed(df: pd.DataFrame) -> bool:
    """Return True if multiple zones share identical coordinates or identical T/RH series."""
    if df.empty or "zone_id" not in df.columns:
        return False
    zones = [z for z in df["zone_id"].dropna().unique()]
    if len(zones) <= 1:
        return False

    if {"latitude", "longitude"}.issubset(df.columns):
        coords = df[["latitude", "longitude"]].dropna().drop_duplicates()
        if len(coords) == 1:
            return True

    if {"timestamp", "temperature_c", "relative_humidity_pct"}.issubset(df.columns):
        grouped = df.dropna(subset=["timestamp"]).groupby("zone_id")
        signatures = []
        for _, g in grouped:
            sig = tuple(
                zip(
                    g["timestamp"].astype(str),
                    g["temperature_c"].round(4),
                    g["relative_humidity_pct"].round(4),
                )
            )
            signatures.append(sig)
        if len(signatures) > 1 and len(set(signatures)) == 1:
            return True
    return False


# ---------------------------------------------------------------------------
# 1. Data Loading
# ---------------------------------------------------------------------------
def fetch_open_meteo_historical(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    timezone_name: str = "Asia/Kolkata",
    zone_ids: list[dict[str, str]] | None = None,
    location_name: str = "Open-Meteo Regional Grid Point",
    timeout: int = 20,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch hourly historical reanalysis data from the Open-Meteo Archive API.

    Note: Returned data is regional ERA5 reanalysis grid data, NOT live venue
    sensor readings. When mapped to multiple zones, all zones receive the
    identical regional reading without fabricated variations.
    """
    if requests is None:
        raise RuntimeError(
            "The 'requests' library is required for API fetching. "
            "Install it with: pip install requests"
        )
    if not (-90.0 <= float(latitude) <= 90.0 and -180.0 <= float(longitude) <= 180.0):
        raise ValueError("Latitude must be in [-90, 90] and longitude in [-180, 180].")

    params = {
        "latitude": float(latitude),
        "longitude": float(longitude),
        "start_date": str(start_date),
        "end_date": str(end_date),
        "hourly": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
        "wind_speed_unit": "ms",
        "timezone": timezone_name,
    }
    request_url = f"{OPEN_METEO_ARCHIVE_URL}?{urlencode(params)}"
    try:
        resp = requests.get(OPEN_METEO_ARCHIVE_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        raise RuntimeError(f"Open-Meteo API request failed: {exc}") from exc

    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or "time" not in hourly:
        raise ValueError("Open-Meteo response is missing expected 'hourly.time' data.")

    resolved_tz_name = payload.get("timezone", timezone_name)
    tz_obj = _resolve_tz(resolved_tz_name, payload.get("utc_offset_seconds"))
    times_raw = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [None] * len(times_raw))
    rhs = hourly.get("relative_humidity_2m", [None] * len(times_raw))
    apparent = hourly.get("apparent_temperature", [None] * len(times_raw))
    wind = hourly.get("wind_speed_10m", [None] * len(times_raw))

    zones = zone_ids or [{"zone_id": "Z1", "zone_name": "Shared Regional Feed"}]
    rows: list[dict[str, Any]] = []
    source_label = "Open-Meteo Historical Weather API (ERA5 reanalysis)"
    for z in zones:
        zid = str(z["zone_id"]).strip()
        zname = str(z.get("zone_name", zid)).strip()
        for t_str, t_c, rh, app_t, ws in zip(times_raw, temps, rhs, apparent, wind):
            try:
                ts_iso = datetime.fromisoformat(str(t_str)).replace(tzinfo=tz_obj).isoformat()
            except ValueError:
                ts_iso = str(t_str)
            rows.append(
                {
                    "timestamp": ts_iso,
                    "zone_id": zid,
                    "zone_name": zname,
                    "temperature_c": t_c,
                    "relative_humidity_pct": rh,
                    "apparent_temperature_c": app_t,
                    "wind_speed_ms": ws,
                    "latitude": payload.get("latitude", latitude),
                    "longitude": payload.get("longitude", longitude),
                    "source": source_label,
                    "data_type": "historical_reanalysis",
                }
            )

    df = pd.DataFrame(rows)
    metadata: dict[str, Any] = {
        "source": source_label,
        "data_type": "historical_reanalysis",
        "request_url": request_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "timezone": resolved_tz_name,
        "period": {"start_date": str(start_date), "end_date": str(end_date)},
        "location": {
            "name": location_name,
            "latitude": _safe_float(payload.get("latitude", latitude), 4),
            "longitude": _safe_float(payload.get("longitude", longitude), 4),
        },
        "units": payload.get("hourly_units", {}),
        "licence": "Weather data by Open-Meteo.com (CC BY 4.0) — regional reanalysis, not venue sensor data.",
        "shared_regional_feed": len(zones) > 1,
        "wbgt_supplied": False,
    }
    return df, metadata


def load_heat_data(
    source_or_file: str | Path | bytes | IO[Any] | dict[str, Any] | pd.DataFrame,
    **api_kwargs: Any,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load environmental time-series data from a CSV, DataFrame, or API config.

    Supported inputs:
    - File path (`str` or `Path`) to a CSV file.
    - File-like object (e.g. Streamlit `UploadedFile`, `StringIO`, `BytesIO`).
    - Raw CSV `bytes`.
    - `pd.DataFrame` (copied so caller data stays untouched).
    - `dict` describing an Open-Meteo historical request
      (`{"provider": "open-meteo", "latitude": ..., "longitude": ..., "start_date": ..., "end_date": ...}`)
      or a pre-fetched Open-Meteo JSON payload (`{"hourly": {...}}`).

    Returns:
      (raw_df, source_metadata)
    """
    retrieved_at = datetime.now(timezone.utc).isoformat()
    metadata: dict[str, Any] = {
        "source": "Unknown CSV source",
        "data_type": "unspecified",
        "retrieved_at": retrieved_at,
        "location": {"name": None, "latitude": None, "longitude": None},
        "request_url": None,
        "input_kind": None,
    }

    if isinstance(source_or_file, pd.DataFrame):
        df = source_or_file.copy()
        metadata["input_kind"] = "dataframe"
    elif isinstance(source_or_file, dict):
        if source_or_file.get("provider") == "open-meteo":
            params = {k: v for k, v in source_or_file.items() if k != "provider"}
            params.update(api_kwargs)
            return fetch_open_meteo_historical(**params)
        if "hourly" in source_or_file and isinstance(source_or_file["hourly"], dict):
            hourly = source_or_file["hourly"]
            times_raw = hourly.get("time", [])
            tz_obj = _resolve_tz(
                source_or_file.get("timezone"),
                source_or_file.get("utc_offset_seconds"),
            )
            zone_id = str(api_kwargs.get("zone_id", "Z1"))
            zone_name = str(api_kwargs.get("zone_name", "Shared Regional Feed"))
            df = pd.DataFrame(
                {
                    "timestamp": [
                        datetime.fromisoformat(str(t)).replace(tzinfo=tz_obj).isoformat()
                        for t in times_raw
                    ],
                    "zone_id": zone_id,
                    "zone_name": zone_name,
                    "temperature_c": hourly.get("temperature_2m"),
                    "relative_humidity_pct": hourly.get("relative_humidity_2m"),
                    "apparent_temperature_c": hourly.get("apparent_temperature"),
                    "wind_speed_ms": hourly.get("wind_speed_10m"),
                    "latitude": source_or_file.get("latitude"),
                    "longitude": source_or_file.get("longitude"),
                    "source": "Open-Meteo Historical Weather API (ERA5 reanalysis)",
                    "data_type": "historical_reanalysis",
                }
            )
            metadata.update(
                {
                    "source": "Open-Meteo Historical Weather API (ERA5 reanalysis)",
                    "data_type": "historical_reanalysis",
                    "timezone": source_or_file.get("timezone"),
                    "location": {
                        "name": api_kwargs.get("location_name", "Open-Meteo Regional Grid Point"),
                        "latitude": _safe_float(source_or_file.get("latitude"), 4),
                        "longitude": _safe_float(source_or_file.get("longitude"), 4),
                    },
                    "input_kind": "open_meteo_payload",
                }
            )
            return df, metadata
        raise ValueError(
            "Unsupported dict input. Use {'provider': 'open-meteo', ...} or an Open-Meteo JSON response."
        )
    elif isinstance(source_or_file, (str, Path)):
        path = Path(source_or_file)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {path}")
        try:
            df = pd.read_csv(path, encoding="utf-8-sig")
        except UnicodeDecodeError:
            df = pd.read_csv(path, encoding="latin-1")
        except Exception as exc:
            raise ValueError(f"Could not read CSV file '{path.name}': {exc}") from exc
        metadata["input_kind"] = "csv_file"
        metadata["file_name"] = path.name
    elif isinstance(source_or_file, bytes):
        if not source_or_file.strip():
            raise ValueError("Uploaded CSV file is empty.")
        try:
            df = pd.read_csv(io.BytesIO(source_or_file), encoding="utf-8-sig")
        except UnicodeDecodeError:
            df = pd.read_csv(io.BytesIO(source_or_file), encoding="latin-1")
        except Exception as exc:
            raise ValueError(f"Could not parse CSV bytes: {exc}") from exc
        metadata["input_kind"] = "csv_bytes"
    elif hasattr(source_or_file, "read"):
        raw_content = source_or_file.read()
        if hasattr(source_or_file, "seek"):
            try:
                source_or_file.seek(0)
            except Exception:
                pass
        if isinstance(raw_content, bytes):
            if not raw_content.strip():
                raise ValueError("Uploaded CSV file is empty.")
            buffer: IO[Any] = io.BytesIO(raw_content)
        else:
            if not str(raw_content).strip():
                raise ValueError("Uploaded CSV file is empty.")
            buffer = io.StringIO(str(raw_content))
        try:
            df = pd.read_csv(buffer)
        except Exception as exc:
            raise ValueError(f"Could not parse uploaded CSV file: {exc}") from exc
        metadata["input_kind"] = "uploaded_file"
        if hasattr(source_or_file, "name"):
            metadata["file_name"] = str(source_or_file.name)
    else:
        raise TypeError(
            "source_or_file must be a CSV path, bytes, file-like object, DataFrame, or Open-Meteo dict."
        )

    # Populate metadata hints from the raw CSV without modifying df
    norm = _normalise_columns(df)
    if "source" in norm.columns:
        sources = sorted({s for s in norm["source"].map(_clean_text).tolist() if s})
        if sources:
            metadata["source"] = "; ".join(sources)
    if "data_type" in norm.columns:
        dtypes = sorted({s for s in norm["data_type"].map(_clean_text).tolist() if s})
        if dtypes:
            metadata["data_type"] = "; ".join(dtypes)
    if "latitude" in norm.columns and "longitude" in norm.columns:
        lat_vals = pd.to_numeric(norm["latitude"], errors="coerce").dropna().unique()
        lon_vals = pd.to_numeric(norm["longitude"], errors="coerce").dropna().unique()
        if len(lat_vals) >= 1 and len(lon_vals) >= 1:
            metadata["location"] = {
                "name": metadata["file_name"] if "file_name" in metadata else "Dataset Location",
                "latitude": _safe_float(lat_vals[0], 4),
                "longitude": _safe_float(lon_vals[0], 4),
            }

    return df, metadata


# ---------------------------------------------------------------------------
# 2. Validation
# ---------------------------------------------------------------------------
def validate_heat_data(df: pd.DataFrame) -> dict[str, Any]:
    """Validate raw environmental weather data without modifying or filling values.

    Checks required columns, numeric types, RH 0-100 range, plausible temperature
    values, timestamps/timezones, missing data, duplicates, chronological order,
    and source/data_type provenance fields.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if df is None or not isinstance(df, pd.DataFrame):
        return {
            "is_valid": False,
            "errors": ["Input data must be a pandas DataFrame."],
            "warnings": [],
            "missing_columns": list(REQUIRED_COLUMNS),
            "row_count": 0,
            "missing_values": {},
            "missing_rows": 0,
            "invalid_timestamps": 0,
            "timezone_status": "unknown",
            "humidity_out_of_range": 0,
            "temperature_out_of_range": 0,
            "duplicate_timestamps": 0,
            "duplicate_zone_timestamps": 0,
            "chronological_order_ok": False,
            "time_range": {"start": None, "end": None},
            "zones_found": [],
            "sources": [],
            "data_types": [],
            "shared_regional_feed": False,
            "wbgt_supplied": False,
        }

    work = _normalise_columns(df)
    missing_cols = [c for c in REQUIRED_COLUMNS if c not in work.columns]
    if missing_cols:
        errors.append(f"Missing required column(s): {', '.join(missing_cols)}.")

    if work.empty:
        errors.append("Dataset contains zero rows.")

    missing_values = {col: int(work[col].isna().sum()) for col in work.columns}
    missing_rows = int(work.isna().any(axis=1).sum())

    # If required columns are missing or empty, return early with full report shape
    if missing_cols or work.empty:
        return {
            "is_valid": False,
            "errors": errors,
            "warnings": warnings,
            "missing_columns": missing_cols,
            "row_count": int(len(work)),
            "missing_values": missing_values,
            "missing_rows": missing_rows,
            "invalid_timestamps": 0,
            "timezone_status": "unknown",
            "humidity_out_of_range": 0,
            "temperature_out_of_range": 0,
            "duplicate_timestamps": 0,
            "duplicate_zone_timestamps": 0,
            "chronological_order_ok": False,
            "time_range": {"start": None, "end": None},
            "zones_found": [],
            "sources": [],
            "data_types": [],
            "shared_regional_feed": False,
            "wbgt_supplied": False,
        }

    # Timestamps and timezone check
    parsed_ts, ts_info = _parse_timestamps_preserving_info(work["timestamp"])
    invalid_ts = ts_info["invalid_count"]
    if invalid_ts > 0:
        errors.append(
            f"Found {invalid_ts} unparseable timestamp(s). Examples: {ts_info['invalid_examples']}."
        )
    if ts_info["timezone_status"] == "naive_assumed_utc_or_default":
        warnings.append(
            "Timestamps do not include timezone offsets (e.g. +05:30 or Z). Confirm source timezone."
        )
    elif ts_info["timezone_status"] == "mixed_naive_and_aware":
        warnings.append("Mixed naive and timezone-aware timestamps found; verify source consistency.")

    valid_ts = parsed_ts.dropna()
    time_range = {
        "start": valid_ts.min().isoformat() if not valid_ts.empty else None,
        "end": valid_ts.max().isoformat() if not valid_ts.empty else None,
    }

    # Numeric validation for temperature_c and relative_humidity_pct
    temp_num = pd.to_numeric(work["temperature_c"], errors="coerce")
    rh_num = pd.to_numeric(work["relative_humidity_pct"], errors="coerce")

    non_numeric_temp = int((work["temperature_c"].notna() & temp_num.isna()).sum())
    non_numeric_rh = int((work["relative_humidity_pct"].notna() & rh_num.isna()).sum())
    if non_numeric_temp > 0:
        errors.append(f"Found {non_numeric_temp} non-numeric temperature_c value(s).")
    if non_numeric_rh > 0:
        errors.append(f"Found {non_numeric_rh} non-numeric relative_humidity_pct value(s).")

    missing_temp = int(temp_num.isna().sum())
    missing_rh = int(rh_num.isna().sum())
    if missing_temp > 0:
        warnings.append(f"{missing_temp} row(s) have missing/invalid temperature_c (not filled).")
    if missing_rh > 0:
        warnings.append(f"{missing_rh} row(s) have missing/invalid relative_humidity_pct (not filled).")

    # Range checks
    rh_out = int(((rh_num < 0.0) | (rh_num > 100.0)).sum())
    if rh_out > 0:
        errors.append(
            f"Found {rh_out} relative_humidity_pct value(s) outside valid 0-100% range."
        )

    temp_out = int(((temp_num < -50.0) | (temp_num > 60.0)).sum())
    if temp_out > 0:
        warnings.append(
            f"Found {temp_out} temperature_c value(s) outside typical -50 to 60 C range; check units (e.g. Fahrenheit vs Celsius)."
        )

    # Zone check
    zones_clean = work["zone_id"].map(_clean_text)
    missing_zones = int(zones_clean.isna().sum())
    if missing_zones > 0:
        errors.append(f"Found {missing_zones} row(s) with missing zone_id.")
    zones_found = sorted({z for z in zones_clean.tolist() if z})

    # Duplicate checks
    valid_ts_df = pd.DataFrame({"zone_id": zones_clean, "timestamp": parsed_ts}).dropna(
        subset=["timestamp"]
    )
    dup_zone_ts = int(valid_ts_df.duplicated(subset=["zone_id", "timestamp"]).sum())
    # Duplicate timestamps across rows for single-zone datasets, or global timestamp repeats
    if len(zones_found) <= 1:
        dup_ts = int(valid_ts_df["timestamp"].duplicated().sum())
    else:
        dup_ts = dup_zone_ts
    if dup_zone_ts > 0:
        warnings.append(
            f"Found {dup_zone_ts} duplicate (zone_id, timestamp) row(s). "
            "Deduplication is logged during cleaning."
        )

    # Chronological order per zone
    chrono_ok = True
    for _, grp in valid_ts_df.groupby("zone_id", dropna=True):
        if not grp["timestamp"].is_monotonic_increasing:
            chrono_ok = False
            break
    if not chrono_ok:
        warnings.append("Rows are not strictly sorted in chronological order within every zone.")

    # Optional provenance columns
    sources = (
        sorted({s for s in work["source"].map(_clean_text).tolist() if s})
        if "source" in work.columns
        else []
    )
    if not sources:
        warnings.append("Column 'source' missing or empty; document data provenance manually.")

    data_types = (
        sorted({s for s in work["data_type"].map(_clean_text).tolist() if s})
        if "data_type" in work.columns
        else []
    )
    if not data_types:
        warnings.append(
            "Column 'data_type' missing or empty; specify historical_observation, "
            "historical_reanalysis, forecast, or synthetic."
        )
    else:
        unknown_dtypes = [d for d in data_types if d.lower() not in KNOWN_DATA_TYPES]
        if unknown_dtypes:
            warnings.append(
                f"Unrecognised data_type label(s): {', '.join(unknown_dtypes)}."
            )

    wbgt_supplied = bool("wbgt_c" in work.columns and pd.to_numeric(work["wbgt_c"], errors="coerce").notna().any())
    if not wbgt_supplied:
        warnings.append(
            "No valid wbgt_c column supplied; WBGT will be reported as Not available "
            "(never calculated from temperature and RH alone)."
        )

    temp_df_for_shared = pd.DataFrame(
        {
            "zone_id": zones_clean,
            "timestamp": parsed_ts,
            "temperature_c": temp_num,
            "relative_humidity_pct": rh_num,
        }
    )
    if "latitude" in work.columns and "longitude" in work.columns:
        temp_df_for_shared["latitude"] = pd.to_numeric(work["latitude"], errors="coerce")
        temp_df_for_shared["longitude"] = pd.to_numeric(work["longitude"], errors="coerce")
    shared_feed = _detect_shared_regional_feed(temp_df_for_shared)
    if shared_feed:
        warnings.append(
            "Multiple zones share identical regional weather readings/coordinates. "
            "Labelled as a shared regional weather feed; no zone-specific variations invented."
        )

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "missing_columns": missing_cols,
        "row_count": int(len(work)),
        "missing_values": missing_values,
        "missing_rows": missing_rows,
        "non_numeric_temperature": non_numeric_temp,
        "non_numeric_humidity": non_numeric_rh,
        "invalid_timestamps": invalid_ts,
        "invalid_timestamp_examples": ts_info["invalid_examples"],
        "timezone_status": ts_info["timezone_status"],
        "timezone_note": ts_info["note"],
        "humidity_out_of_range": rh_out,
        "temperature_out_of_range": temp_out,
        "duplicate_timestamps": dup_ts,
        "duplicate_zone_timestamps": dup_zone_ts,
        "chronological_order_ok": chrono_ok,
        "time_range": time_range,
        "zones_found": zones_found,
        "sources": sources,
        "data_types": data_types,
        "shared_regional_feed": shared_feed,
        "wbgt_supplied": wbgt_supplied,
    }


# ---------------------------------------------------------------------------
# 3. Cleaning & Standardisation
# ---------------------------------------------------------------------------
def clean_heat_data(
    df: pd.DataFrame,
    default_timezone: str | None = None,
    default_source: str | None = None,
    default_data_type: str | None = None,
    drop_duplicates: bool = True,
) -> pd.DataFrame:
    """Standardise column names, types, timestamps, ordering, and quality notes.

    Does NOT mutate the input DataFrame and does NOT silently fill or invent
    missing temperature, humidity, or WBGT values. Out-of-range RH values
    (< 0 or > 100) are preserved as flagged notes and excluded from Heat Index
    calculation rather than silently altered.

    Cleaning notes are attached in `clean_df.attrs["cleaning_notes"]` and
    `clean_df.attrs["timezone_note"]`.
    """
    notes: list[str] = []
    work = _normalise_columns(df)

    missing_cols = [c for c in REQUIRED_COLUMNS if c not in work.columns]
    if missing_cols:
        raise ValueError(f"Cannot clean data; missing required column(s): {', '.join(missing_cols)}.")

    # Standardise zone_id and optional zone_name
    work["zone_id"] = work["zone_id"].map(_clean_text)
    if "zone_name" in work.columns:
        work["zone_name"] = work["zone_name"].map(_clean_text).fillna(work["zone_id"])
    else:
        work["zone_name"] = work["zone_id"]

    # Standardise provenance columns without overwriting actual source values
    if "source" in work.columns:
        work["source"] = work["source"].map(_clean_text)
        if default_source:
            filled = int(work["source"].isna().sum())
            work["source"] = work["source"].fillna(default_source)
            if filled:
                notes.append(f"Applied supplied default source label to {filled} row(s) with empty source.")
    else:
        work["source"] = default_source or "Unspecified source"
        notes.append("Added 'source' column from metadata/default label (not present in raw CSV).")

    if "data_type" in work.columns:
        work["data_type"] = work["data_type"].map(_clean_text)
        if default_data_type:
            filled = int(work["data_type"].isna().sum())
            work["data_type"] = work["data_type"].fillna(default_data_type)
            if filled:
                notes.append(f"Applied supplied default data_type label to {filled} row(s) with empty data_type.")
    else:
        work["data_type"] = default_data_type or "unspecified"
        notes.append("Added 'data_type' column from metadata/default label (not present in raw CSV).")

    # Numeric conversion (never fills missing values)
    for col in NUMERIC_COLUMNS:
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    # Ensure optional wbgt_c is never fabricated
    if "wbgt_c" not in work.columns:
        work["wbgt_c"] = np.nan

    # Parse timestamps while documenting timezone handling
    parsed_ts, ts_info = _parse_timestamps_preserving_info(
        work["timestamp"], default_timezone=default_timezone
    )
    work["timestamp"] = parsed_ts
    notes.append(ts_info["note"])
    if ts_info["invalid_count"] > 0:
        notes.append(
            f"Left {ts_info['invalid_count']} unparseable timestamp(s) as NaT (no dates invented)."
        )

    # Row-level quality flags (non-destructive)
    row_notes: list[list[str]] = [[] for _ in range(len(work))]
    for idx in range(len(work)):
        ts_val = work["timestamp"].iloc[idx]
        t_val = work["temperature_c"].iloc[idx]
        rh_val = work["relative_humidity_pct"].iloc[idx]
        zid_val = work["zone_id"].iloc[idx]
        if pd.isna(zid_val):
            row_notes[idx].append("missing_zone_id")
        if pd.isna(ts_val):
            row_notes[idx].append("invalid_timestamp")
        if pd.isna(t_val):
            row_notes[idx].append("missing_or_invalid_temperature")
        elif t_val < -50.0 or t_val > 60.0:
            row_notes[idx].append("temperature_out_of_typical_range")
        if pd.isna(rh_val):
            row_notes[idx].append("missing_or_invalid_humidity")
        elif rh_val < 0.0 or rh_val > 100.0:
            row_notes[idx].append("humidity_out_of_range_0_100")
    work["quality_note"] = ["; ".join(items) if items else "ok" for items in row_notes]

    # Sort chronologically within each zone (NaT placed at end)
    work = work.sort_values(by=["zone_id", "timestamp"], na_position="last").reset_index(drop=True)

    # Documented deduplication on (zone_id, timestamp) for valid timestamps
    duplicates_dropped = 0
    if drop_duplicates:
        valid_mask = work["zone_id"].notna() & work["timestamp"].notna()
        dup_mask = valid_mask & work.duplicated(subset=["zone_id", "timestamp"], keep="last")
        duplicates_dropped = int(dup_mask.sum())
        if duplicates_dropped > 0:
            work = work.loc[~dup_mask].reset_index(drop=True)
            notes.append(
                f"Removed {duplicates_dropped} duplicate (zone_id, timestamp) row(s), keeping the last occurrence."
            )

    # Preserve standard column ordering followed by any extras
    preferred = [
        "timestamp",
        "zone_id",
        "zone_name",
        "temperature_c",
        "relative_humidity_pct",
        "wind_speed_ms",
        "apparent_temperature_c",
        "wbgt_c",
        "solar_radiation",
        "latitude",
        "longitude",
        "source",
        "data_type",
        "quality_note",
    ]
    cols_present = [c for c in preferred if c in work.columns]
    extras = [c for c in work.columns if c not in cols_present]
    work = work[cols_present + extras]

    work.attrs["cleaning_notes"] = notes
    work.attrs["timezone_note"] = ts_info["note"]
    work.attrs["target_timezone"] = ts_info["target_timezone"]
    work.attrs["duplicates_dropped"] = duplicates_dropped
    work.attrs["shared_regional_feed"] = _detect_shared_regional_feed(work)
    return work


# ---------------------------------------------------------------------------
# 4. Heat Index Calculation (NOAA / NWS Rothfusz Regression)
# ---------------------------------------------------------------------------
def calculate_heat_index(temp_c: float | None, rh_pct: float | None) -> dict[str, Any]:
    """Calculate the NOAA/NWS Heat Index estimate from air temperature (°C) and RH (%).

    Method reference:
      US National Weather Service (WPC) - Heat Index Equation
      https://www.wpc.ncep.noaa.gov/html/heatindex_equation.shtml

    Steps:
      1. Validate finite numeric inputs and 0 <= RH <= 100.
      2. Convert air temperature from °C to °F.
      3. Apply NWS Steadman screening formula averaged with T.
      4. If T < 80 °F (26.7 °C) or the screened average < 80 °F, return
         unavailable/not applicable (do not force a regression value).
      5. If T > 125 °F (51.7 °C), return unavailable (beyond regression range).
      6. Apply full Rothfusz regression and NWS low-RH / high-RH adjustments.
      7. Convert back to °C.

    IMPORTANT: Heat Index estimates apparent heat in shade with light wind.
    It is NOT WBGT and must never be labelled as WBGT.

    Returns a dict:
      heat_index_c : float | None
      heat_index_f : float | None
      applicable   : bool
      method       : str
      adjustment   : str
      reason       : str | None
    """
    unavailable_base = {
        "heat_index_c": None,
        "heat_index_f": None,
        "applicable": False,
        "adjustment": "none",
    }

    t_c = _safe_float(temp_c)
    rh = _safe_float(rh_pct)
    if t_c is None or rh is None:
        return {
            **unavailable_base,
            "method": "Heat Index not applicable (missing or non-numeric input)",
            "reason": "Both temperature_c and relative_humidity_pct must be valid numbers.",
        }
    if not (0.0 <= rh <= 100.0):
        return {
            **unavailable_base,
            "method": "Heat Index not applicable (invalid relative humidity)",
            "reason": f"Relative humidity {rh:.1f}% is outside the valid 0-100% range.",
        }

    t_f = t_c * 9.0 / 5.0 + 32.0
    hi_simple = 0.5 * (t_f + 61.0 + ((t_f - 68.0) * 1.2) + (rh * 0.094))
    hi_avg = 0.5 * (hi_simple + t_f)

    if t_f < 80.0 or hi_avg < 80.0:
        return {
            **unavailable_base,
            "method": "Heat Index not applicable (below NWS 80 F / 26.7 C threshold)",
            "reason": (
                f"Input ({t_c:.1f} C / {t_f:.1f} F, {rh:.1f}% RH; Steadman avg {hi_avg:.1f} F) "
                "is outside the NOAA/NWS Rothfusz Heat Index applicable range."
            ),
        }

    if t_f > 125.0:
        return {
            **unavailable_base,
            "method": "Heat Index not applicable (above supported regression range)",
            "reason": (
                f"Temperature {t_c:.1f} C ({t_f:.1f} F) exceeds the supported upper bound "
                "for prototype Rothfusz regression reporting."
            ),
        }

    hi_f = (
        -42.379
        + 2.04901523 * t_f
        + 10.14333127 * rh
        - 0.22475541 * t_f * rh
        - 0.00683783 * (t_f ** 2)
        - 0.05481717 * (rh ** 2)
        + 0.00122874 * (t_f ** 2) * rh
        + 0.00085282 * t_f * (rh ** 2)
        - 0.00000199 * (t_f ** 2) * (rh ** 2)
    )

    adjustment = "none"
    if rh < 13.0 and 80.0 <= t_f <= 112.0:
        adj = ((13.0 - rh) / 4.0) * math.sqrt((17.0 - abs(t_f - 95.0)) / 17.0)
        hi_f -= adj
        adjustment = "low_humidity_nws_adjustment"
    elif rh > 85.0 and 80.0 <= t_f <= 87.0:
        adj = ((rh - 85.0) / 10.0) * ((87.0 - t_f) / 5.0)
        hi_f += adj
        adjustment = "high_humidity_nws_adjustment"

    hi_c = (hi_f - 32.0) * 5.0 / 9.0
    note = None
    if t_f > 112.0:
        note = "Air temperature exceeds 112 F (44.4 C); above standard NWS low-humidity adjustment range."

    return {
        "heat_index_c": round(hi_c, 1),
        "heat_index_f": round(hi_f, 1),
        "applicable": True,
        "method": "NOAA/NWS Heat Index estimate (Rothfusz regression)",
        "adjustment": adjustment,
        "reason": note,
    }


# ---------------------------------------------------------------------------
# 5. Status Classification (Illustrative Prototype Bands)
# ---------------------------------------------------------------------------
def classify_heat_status(
    value: float | None,
    config: dict[str, Any] | None = None,
) -> str:
    """Classify a Heat Index estimate (°C) into an illustrative display band.

    Returns "Green", "Amber", "Red", or "Unavailable".
    Thresholds are configurable and represent illustrative project bands ONLY,
    not official medical, occupational, or public-safety limits.
    """
    cfg = config or DEFAULT_STATUS_CONFIG
    amber_min = float(cfg["amber_min_c"])
    red_min = float(cfg["red_min_c"])
    if amber_min >= red_min:
        raise ValueError("Invalid status config: amber_min_c must be less than red_min_c.")

    num = _safe_float(value)
    if num is None:
        return "Unavailable"
    if num >= red_min:
        return "Red"
    if num >= amber_min:
        return "Amber"
    return "Green"


# ---------------------------------------------------------------------------
# 6. Per-Zone Summary
# ---------------------------------------------------------------------------
def _enrich_with_heat_index(
    df: pd.DataFrame,
    status_config: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Return a copy with Heat Index estimate, method, adjustment, and status columns."""
    out = df.copy()
    cfg = status_config or DEFAULT_STATUS_CONFIG
    hi_results = [
        calculate_heat_index(t, r)
        for t, r in zip(out["temperature_c"], out["relative_humidity_pct"])
    ]
    out["heat_index_c"] = [res["heat_index_c"] for res in hi_results]
    out["heat_index_f"] = [res["heat_index_f"] for res in hi_results]
    out["heat_index_applicable"] = [res["applicable"] for res in hi_results]
    out["method"] = [res["method"] for res in hi_results]
    out["heat_index_adjustment"] = [res["adjustment"] for res in hi_results]
    out["heat_index_reason"] = [res["reason"] for res in hi_results]
    out["heat_status"] = [classify_heat_status(v, cfg) for v in out["heat_index_c"]]
    return out


def summarise_zone_heat(
    df: pd.DataFrame,
    status_config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return latest valid environmental readings and summary stats per zone."""
    if df is None or df.empty:
        return []

    cfg = status_config or DEFAULT_STATUS_CONFIG
    enriched = (
        df.copy()
        if {"heat_index_c", "heat_status", "method"}.issubset(df.columns)
        else _enrich_with_heat_index(df, cfg)
    )
    shared_feed = bool(df.attrs.get("shared_regional_feed", _detect_shared_regional_feed(enriched)))

    zone_results: list[dict[str, Any]] = []
    for zid, grp in enriched.groupby("zone_id", dropna=True, sort=True):
        grp_sorted = grp.sort_values("timestamp", na_position="first")
        # Latest row with valid timestamp AND valid T & RH preferred; else latest timestamp row
        valid_reading_rows = grp_sorted.dropna(
            subset=["timestamp", "temperature_c", "relative_humidity_pct"]
        )
        if not valid_reading_rows.empty:
            latest = valid_reading_rows.iloc[-1]
        else:
            valid_ts_rows = grp_sorted.dropna(subset=["timestamp"])
            latest = valid_ts_rows.iloc[-1] if not valid_ts_rows.empty else grp_sorted.iloc[-1]

        wbgt_val = _safe_float(latest.get("wbgt_c"), 2) if "wbgt_c" in latest else None
        wbgt_available = wbgt_val is not None
        ts_val = latest.get("timestamp")
        ts_iso = ts_val.isoformat() if pd.notna(ts_val) else None

        valid_hi = grp_sorted["heat_index_c"].dropna()
        valid_temp = grp_sorted["temperature_c"].dropna()
        valid_rh = grp_sorted["relative_humidity_pct"].dropna()
        valid_wbgt = grp_sorted["wbgt_c"].dropna() if "wbgt_c" in grp_sorted.columns else pd.Series(dtype=float)

        zone_entry: dict[str, Any] = {
            "zone_id": str(zid),
            "zone_name": _clean_text(latest.get("zone_name")) or str(zid),
            "timestamp": ts_iso,
            "temperature_c": _safe_float(latest.get("temperature_c"), 2),
            "relative_humidity_pct": _safe_float(latest.get("relative_humidity_pct"), 1),
            "wind_speed_ms": _safe_float(latest.get("wind_speed_ms"), 2)
            if "wind_speed_ms" in latest
            else None,
            "apparent_temperature_c": _safe_float(latest.get("apparent_temperature_c"), 2)
            if "apparent_temperature_c" in latest
            else None,
            "solar_radiation": _safe_float(latest.get("solar_radiation"), 2)
            if "solar_radiation" in latest
            else None,
            "heat_index_c": _safe_float(latest.get("heat_index_c"), 1),
            "wbgt_c": wbgt_val,
            "wbgt_available": wbgt_available,
            "wbgt_note": (
                "Source-supplied WBGT (not derived from T/RH alone)."
                if wbgt_available
                else "Not available (never calculated from temperature and RH alone)."
            ),
            "heat_status": str(latest.get("heat_status", "Unavailable")),
            "method": str(latest.get("method", "Heat Index not applicable")),
            "source": _clean_text(latest.get("source")) or "Unspecified source",
            "data_type": _clean_text(latest.get("data_type")) or "unspecified",
            "shared_regional_feed": shared_feed,
            "summary": {
                "record_count": int(len(grp_sorted)),
                "valid_temp_rh_count": int(len(valid_reading_rows)),
                "missing_temp_count": int(grp_sorted["temperature_c"].isna().sum()),
                "missing_rh_count": int(grp_sorted["relative_humidity_pct"].isna().sum()),
                "temp_min_c": _safe_float(valid_temp.min(), 1) if not valid_temp.empty else None,
                "temp_mean_c": _safe_float(valid_temp.mean(), 1) if not valid_temp.empty else None,
                "temp_max_c": _safe_float(valid_temp.max(), 1) if not valid_temp.empty else None,
                "rh_min_pct": _safe_float(valid_rh.min(), 1) if not valid_rh.empty else None,
                "rh_mean_pct": _safe_float(valid_rh.mean(), 1) if not valid_rh.empty else None,
                "rh_max_pct": _safe_float(valid_rh.max(), 1) if not valid_rh.empty else None,
                "applicable_heat_index_count": int(len(valid_hi)),
                "heat_index_max_c": _safe_float(valid_hi.max(), 1) if not valid_hi.empty else None,
                "heat_index_mean_c": _safe_float(valid_hi.mean(), 1) if not valid_hi.empty else None,
                "wbgt_record_count": int(len(valid_wbgt)),
            },
        }
        zone_results.append(zone_entry)

    return zone_results


# ---------------------------------------------------------------------------
# 7. End-to-End Orchestrator
# ---------------------------------------------------------------------------
def process_heat_data(
    source_or_file: str | Path | bytes | IO[Any] | dict[str, Any] | pd.DataFrame,
    status_config: dict[str, Any] | None = None,
    default_timezone: str | None = None,
    default_source: str | None = None,
    default_data_type: str | None = None,
    location: dict[str, Any] | None = None,
    drop_duplicates: bool = True,
    **api_kwargs: Any,
) -> dict[str, Any]:
    """Coordinate loading, validation, cleaning, Heat Index calculation, and output.

    Returns a structured dict ready for Module 3 integration and JSON export:
      source, data_type, location, retrieved_at, timezone, is_live_sensor,
      limitations, status_config, zone_results, history, data_quality.
    """
    cfg = dict(status_config or DEFAULT_STATUS_CONFIG)
    raw_df, load_meta = load_heat_data(source_or_file, **api_kwargs)
    quality = validate_heat_data(raw_df)

    # Do not fabricate cleaned results when required columns are absent or dataset is empty
    if quality["missing_columns"] or raw_df.empty:
        return _to_json_safe(
            {
                "source": default_source or load_meta.get("source") or "Unspecified source",
                "data_type": default_data_type or load_meta.get("data_type") or "unspecified",
                "location": location or load_meta.get("location") or {"name": None, "latitude": None, "longitude": None},
                "retrieved_at": load_meta.get("retrieved_at"),
                "timezone": default_timezone or load_meta.get("timezone"),
                "request_url": load_meta.get("request_url"),
                "is_live_sensor": False,
                "limitations": STANDARD_LIMITATIONS,
                "status_config": cfg,
                "zone_results": [],
                "history": [],
                "data_quality": quality,
            }
        )

    eff_source = default_source or (
        load_meta.get("source") if load_meta.get("source") != "Unknown CSV source" else None
    )
    eff_data_type = default_data_type or (
        load_meta.get("data_type") if load_meta.get("data_type") != "unspecified" else None
    )

    clean_df = clean_heat_data(
        raw_df,
        default_timezone=default_timezone,
        default_source=eff_source,
        default_data_type=eff_data_type,
        drop_duplicates=drop_duplicates,
    )
    enriched_df = _enrich_with_heat_index(clean_df, status_config=cfg)
    enriched_df.attrs["shared_regional_feed"] = clean_df.attrs.get("shared_regional_feed", False)
    zone_results = summarise_zone_heat(enriched_df, status_config=cfg)

    history_cols = [
        "timestamp",
        "zone_id",
        "zone_name",
        "temperature_c",
        "relative_humidity_pct",
        "wind_speed_ms",
        "apparent_temperature_c",
        "wbgt_c",
        "solar_radiation",
        "heat_index_c",
        "heat_status",
        "method",
        "source",
        "data_type",
        "quality_note",
    ]
    present_cols = [c for c in history_cols if c in enriched_df.columns]
    history_records = _to_json_safe(enriched_df[present_cols].to_dict(orient="records"))

    quality_out = dict(quality)
    quality_out["cleaning_notes"] = clean_df.attrs.get("cleaning_notes", [])
    quality_out["duplicates_dropped"] = clean_df.attrs.get("duplicates_dropped", 0)
    quality_out["cleaned_row_count"] = int(len(enriched_df))

    final_source = (
        "; ".join(sorted({z["source"] for z in zone_results if z.get("source")}))
        or eff_source
        or "Unspecified source"
    )
    final_data_type = (
        "; ".join(sorted({z["data_type"] for z in zone_results if z.get("data_type")}))
        or eff_data_type
        or "unspecified"
    )
    final_location = location or load_meta.get("location") or {
        "name": None,
        "latitude": None,
        "longitude": None,
    }

    return _to_json_safe(
        {
            "source": final_source,
            "data_type": final_data_type,
            "location": final_location,
            "retrieved_at": load_meta.get("retrieved_at"),
            "timezone": clean_df.attrs.get("target_timezone") or load_meta.get("timezone"),
            "request_url": load_meta.get("request_url"),
            "licence": load_meta.get("licence"),
            "is_live_sensor": False,
            "limitations": STANDARD_LIMITATIONS,
            "status_config": cfg,
            "zone_results": zone_results,
            "history": history_records,
            "data_quality": quality_out,
        }
    )


# ---------------------------------------------------------------------------
# 8. Dashboard & Export Helpers (mirrors crowd_detection.to_dashboard_data)
# ---------------------------------------------------------------------------
def to_dashboard_data(result: dict[str, Any]) -> dict[str, Any]:
    """Convert a Module 2 result to the field names expected by app.py (Module 4).

    Mirrors `crowd_detection.to_dashboard_data()` without modifying `app.py` and
    without computing `combined_risk` (which belongs to Module 3).

    Translates Module 2's `"Unavailable"` status to `app.py`'s `"Unknown"`.
    """
    zones_out = []
    for z in result.get("zone_results", []):
        status = z.get("heat_status", "Unavailable")
        mapped_risk = status if status in ("Green", "Amber", "Red") else "Unknown"
        zones_out.append(
            {
                "zone_id": z["zone_id"],
                "zone_name": z.get("zone_name", z["zone_id"]),
                "temperature": z.get("temperature_c"),
                "humidity": z.get("relative_humidity_pct"),
                "heat_risk": mapped_risk,
            }
        )
    return {
        "zones": zones_out,
        "heat_metadata": {
            "source": result.get("source"),
            "data_type": result.get("data_type"),
            "location": result.get("location"),
            "timezone": result.get("timezone"),
            "is_live_sensor": False,
            "wbgt_available": any(
                z.get("wbgt_available", False) for z in result.get("zone_results", [])
            ),
            "status_label": (result.get("status_config") or {}).get(
                "label", DEFAULT_STATUS_CONFIG["label"]
            ),
        },
    }


def result_to_json(result: dict[str, Any], indent: int = 2) -> str:
    """Serialise the Module 2 result dict to strict JSON (no NaN/Infinity tokens)."""
    return json.dumps(_to_json_safe(result), indent=indent, allow_nan=False)


def clean_df_to_csv(df: pd.DataFrame) -> str:
    """Export cleaned/enriched time-series DataFrame as UTF-8 CSV text."""
    return df.to_csv(index=False)


def zone_summary_to_csv(result: dict[str, Any]) -> str:
    """Export per-zone latest summaries as UTF-8 CSV text."""
    rows = []
    for z in result.get("zone_results", []):
        summary = z.get("summary") or {}
        flat = {
            "zone_id": z.get("zone_id"),
            "zone_name": z.get("zone_name"),
            "timestamp": z.get("timestamp"),
            "temperature_c": z.get("temperature_c"),
            "relative_humidity_pct": z.get("relative_humidity_pct"),
            "wind_speed_ms": z.get("wind_speed_ms"),
            "apparent_temperature_c": z.get("apparent_temperature_c"),
            "wbgt_c": z.get("wbgt_c"),
            "wbgt_available": z.get("wbgt_available"),
            "heat_index_c": z.get("heat_index_c"),
            "heat_status": z.get("heat_status"),
            "method": z.get("method"),
            "source": z.get("source"),
            "data_type": z.get("data_type"),
            "shared_regional_feed": z.get("shared_regional_feed"),
            "temp_min_c": summary.get("temp_min_c"),
            "temp_mean_c": summary.get("temp_mean_c"),
            "temp_max_c": summary.get("temp_max_c"),
            "rh_min_pct": summary.get("rh_min_pct"),
            "rh_mean_pct": summary.get("rh_mean_pct"),
            "rh_max_pct": summary.get("rh_max_pct"),
            "applicable_heat_index_count": summary.get("applicable_heat_index_count"),
            "record_count": summary.get("record_count"),
        }
        rows.append(flat)
    return pd.DataFrame(rows).to_csv(index=False)
