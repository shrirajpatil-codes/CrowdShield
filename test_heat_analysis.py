"""Acceptance tests for CrowdShield Module 2 (heat_analysis.py).

Covers the Section 11 testing checklist from the Module 2 Team Development Guide:
  - Valid CSV loading and summary
  - Missing required column rejection
  - Bad timestamp detection (no invented dates)
  - Relative humidity 0-100 range checks
  - Missing data preservation (no silent filling)
  - Duplicate row detection and documented deduplication
  - Timezone preservation and explicit conversion
  - NOAA/NWS Heat Index applicability & Rothfusz adjustments
  - WBGT never fabricated from T/RH alone; source-supplied WBGT preserved
  - Configurable illustrative status band boundaries
  - Zone mapping & shared regional feed detection
  - Strict JSON / CSV exports and Module 4 dashboard bridge
  - Raw input immutability & Open-Meteo payload parsing

Run with:
    python -m unittest test_heat_analysis.py -v
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

import heat_analysis as ha

SAMPLE_CSV = Path(__file__).parent / "sample_heat_data.csv"


class TestHeatAnalysis(unittest.TestCase):
    def test_valid_sample_csv(self) -> None:
        res = ha.process_heat_data(SAMPLE_CSV)
        q = res["data_quality"]
        self.assertTrue(q["is_valid"], msg=f"Errors: {q['errors']}")
        self.assertEqual(q["row_count"], 72)
        self.assertEqual(q["cleaned_row_count"], 72)
        self.assertEqual(q["missing_rows"], 0)
        self.assertEqual(q["duplicate_zone_timestamps"], 0)
        self.assertEqual(q["timezone_status"], "timezone_aware")
        self.assertTrue(q["shared_regional_feed"])
        self.assertFalse(q["wbgt_supplied"])
        self.assertFalse(res["is_live_sensor"])
        self.assertEqual(len(res["zone_results"]), 3)
        for z in res["zone_results"]:
            self.assertIsNone(z["wbgt_c"])
            self.assertFalse(z["wbgt_available"])
            self.assertEqual(z["data_type"], "synthetic")
            self.assertTrue(z["shared_regional_feed"])
            # Latest sample row is 23:00 at 25.2 C -> below NWS 26.7 C threshold
            self.assertIsNone(z["heat_index_c"])
            self.assertEqual(z["heat_status"], "Unavailable")

    def test_sample_csv_covers_multiple_heat_bands(self) -> None:
        res = ha.process_heat_data(SAMPLE_CSV)
        z1_statuses = {h["heat_status"] for h in res["history"] if h["zone_id"] == "Z1"}
        self.assertTrue({"Unavailable", "Green", "Amber", "Red"}.issubset(z1_statuses))

    def test_missing_required_column(self) -> None:
        df = pd.DataFrame({
            "timestamp": ["2026-04-01T10:00:00+05:30"],
            "zone_id": ["Z1"],
            "temperature_c": [34.0],
        })
        res = ha.process_heat_data(df)
        self.assertFalse(res["data_quality"]["is_valid"])
        self.assertIn("relative_humidity_pct", res["data_quality"]["missing_columns"])
        self.assertEqual(res["zone_results"], [])

    def test_empty_csv_and_bytes(self) -> None:
        with self.assertRaises(ValueError):
            ha.load_heat_data(b"   ")
        res = ha.process_heat_data(pd.DataFrame(columns=list(ha.REQUIRED_COLUMNS)))
        self.assertFalse(res["data_quality"]["is_valid"])
        self.assertEqual(res["zone_results"], [])

    def test_bad_timestamp_flagged_without_invented_dates(self) -> None:
        df = pd.DataFrame({
            "timestamp": ["invalid-date", "2026-04-01T11:00:00+05:30"],
            "zone_id": ["Z1", "Z1"],
            "temperature_c": [34.0, 35.0],
            "relative_humidity_pct": [50, 48],
        })
        res = ha.process_heat_data(df)
        self.assertFalse(res["data_quality"]["is_valid"])
        self.assertEqual(res["data_quality"]["invalid_timestamps"], 1)
        nat_rows = [h for h in res["history"] if h["timestamp"] is None]
        self.assertEqual(len(nat_rows), 1)

    def test_humidity_out_of_range_flagged_and_excluded_from_hi(self) -> None:
        df = pd.DataFrame({
            "timestamp": ["2026-04-01T10:00:00+05:30", "2026-04-01T11:00:00+05:30"],
            "zone_id": ["Z1", "Z1"],
            "temperature_c": [34.0, 35.0],
            "relative_humidity_pct": [-5, 115],
        })
        res = ha.process_heat_data(df)
        self.assertFalse(res["data_quality"]["is_valid"])
        self.assertEqual(res["data_quality"]["humidity_out_of_range"], 2)
        self.assertTrue(all(h["heat_index_c"] is None for h in res["history"]))

    def test_missing_data_reported_never_filled(self) -> None:
        df = pd.DataFrame({
            "timestamp": ["2026-04-01T10:00:00+05:30", "2026-04-01T11:00:00+05:30"],
            "zone_id": ["Z1", "Z1"],
            "temperature_c": [34.0, None],
            "relative_humidity_pct": [50, 48],
        })
        res = ha.process_heat_data(df)
        self.assertEqual(res["data_quality"]["missing_rows"], 1)
        self.assertEqual(res["zone_results"][0]["timestamp"], "2026-04-01T10:00:00+05:30")
        self.assertIsNone(res["history"][1]["temperature_c"])

    def test_duplicates_and_chronological_order(self) -> None:
        df = pd.DataFrame({
            "timestamp": [
                "2026-04-01T11:00:00+05:30",
                "2026-04-01T10:00:00+05:30",
                "2026-04-01T10:00:00+05:30",
            ],
            "zone_id": ["Z1", "Z1", "Z1"],
            "temperature_c": [35.0, 33.0, 34.0],
            "relative_humidity_pct": [45, 50, 48],
        })
        res = ha.process_heat_data(df)
        self.assertEqual(res["data_quality"]["duplicate_zone_timestamps"], 1)
        self.assertEqual(res["data_quality"]["duplicates_dropped"], 1)
        self.assertFalse(res["data_quality"]["chronological_order_ok"])
        self.assertEqual(res["data_quality"]["cleaned_row_count"], 2)
        self.assertEqual(res["history"][0]["temperature_c"], 34.0)

    def test_timezone_naive_warning_and_explicit_conversion(self) -> None:
        df = pd.DataFrame({
            "timestamp": ["2026-04-01T10:00:00"],
            "zone_id": ["Z1"],
            "temperature_c": [34.0],
            "relative_humidity_pct": [50],
        })
        res = ha.process_heat_data(df)
        self.assertEqual(res["data_quality"]["timezone_status"], "naive_assumed_utc_or_default")
        res_tz = ha.process_heat_data(df, default_timezone="Asia/Kolkata")
        self.assertIn("+05:30", res_tz["zone_results"][0]["timestamp"])

    def test_noaa_nws_heat_index_applicability_and_adjustments(self) -> None:
        # 90 F (32.222 C), 50% RH -> NWS chart ~95 F (34.8 C)
        hi1 = ha.calculate_heat_index(32.222, 50)
        self.assertTrue(hi1["applicable"])
        self.assertAlmostEqual(hi1["heat_index_c"], 34.8, delta=0.3)

        # 34.2 C (93.56 F), 48% RH -> ~38.2 C (100.7 F)
        hi2 = ha.calculate_heat_index(34.2, 48)
        self.assertTrue(hi2["applicable"])
        self.assertAlmostEqual(hi2["heat_index_c"], 38.2, delta=0.5)

        # Below NWS threshold
        hi_cool = ha.calculate_heat_index(20.0, 50)
        self.assertFalse(hi_cool["applicable"])
        self.assertIsNone(hi_cool["heat_index_c"])

        # Above supported regression upper guard
        hi_extreme = ha.calculate_heat_index(55.0, 50)
        self.assertFalse(hi_extreme["applicable"])
        self.assertIsNone(hi_extreme["heat_index_c"])

        # Low humidity adjustment: RH < 13%, 80 <= T(F) <= 112
        hi_low = ha.calculate_heat_index(37.78, 10)
        self.assertTrue(hi_low["applicable"])
        self.assertEqual(hi_low["adjustment"], "low_humidity_nws_adjustment")

        # High humidity adjustment: RH > 85%, 80 <= T(F) <= 87
        hi_high = ha.calculate_heat_index(28.89, 90)
        self.assertTrue(hi_high["applicable"])
        self.assertEqual(hi_high["adjustment"], "high_humidity_nws_adjustment")

    def test_wbgt_never_fabricated_and_preserved_when_supplied(self) -> None:
        df_no_wbgt = pd.DataFrame({
            "timestamp": ["2026-04-01T12:00:00+05:30"],
            "zone_id": ["Z1"],
            "temperature_c": [34.0],
            "relative_humidity_pct": [55],
        })
        r1 = ha.process_heat_data(df_no_wbgt)
        self.assertIsNone(r1["zone_results"][0]["wbgt_c"])
        self.assertFalse(r1["zone_results"][0]["wbgt_available"])

        df_wbgt = df_no_wbgt.copy()
        df_wbgt["wbgt_c"] = [29.4]
        df_wbgt["source"] = ["Test Station"]
        df_wbgt["data_type"] = ["historical_observation"]
        r2 = ha.process_heat_data(df_wbgt)
        self.assertEqual(r2["zone_results"][0]["wbgt_c"], 29.4)
        self.assertTrue(r2["zone_results"][0]["wbgt_available"])

    def test_status_band_boundaries(self) -> None:
        cfg = {"amber_min_c": 32.0, "red_min_c": 39.0}
        self.assertEqual(ha.classify_heat_status(None, cfg), "Unavailable")
        self.assertEqual(ha.classify_heat_status(31.9, cfg), "Green")
        self.assertEqual(ha.classify_heat_status(32.0, cfg), "Amber")
        self.assertEqual(ha.classify_heat_status(38.9, cfg), "Amber")
        self.assertEqual(ha.classify_heat_status(39.0, cfg), "Red")
        with self.assertRaises(ValueError):
            ha.classify_heat_status(35.0, {"amber_min_c": 40.0, "red_min_c": 35.0})

    def test_open_meteo_payload_parsing(self) -> None:
        payload = {
            "latitude": 16.705,
            "longitude": 74.243,
            "timezone": "Asia/Kolkata",
            "utc_offset_seconds": 19800,
            "hourly": {
                "time": ["2026-04-01T10:00", "2026-04-01T11:00"],
                "temperature_2m": [32.0, 34.0],
                "relative_humidity_2m": [50, 48],
                "apparent_temperature": [34.5, 36.2],
                "wind_speed_10m": [2.4, 3.1],
            },
        }
        res = ha.process_heat_data(payload, zone_id="Z1", zone_name="Main Entrance")
        self.assertEqual(res["data_type"], "historical_reanalysis")
        self.assertEqual(res["zone_results"][0]["wind_speed_ms"], 3.1)
        self.assertEqual(res["zone_results"][0]["apparent_temperature_c"], 36.2)
        self.assertIn("+05:30", res["zone_results"][0]["timestamp"])

    def test_exports_and_dashboard_bridge(self) -> None:
        res = ha.process_heat_data(SAMPLE_CSV)
        parsed = json.loads(ha.result_to_json(res))
        self.assertIn("zone_results", parsed)
        self.assertIn("history", parsed)
        self.assertIn("data_quality", parsed)

        summary_csv = ha.zone_summary_to_csv(res)
        self.assertIn("zone_id", summary_csv)
        self.assertIn("Z1", summary_csv)

        dash = ha.to_dashboard_data(res)
        self.assertEqual(len(dash["zones"]), 3)
        for dz in dash["zones"]:
            self.assertEqual(
                set(dz.keys()),
                {"zone_id", "zone_name", "temperature", "humidity", "heat_risk"},
            )
            self.assertIn(dz["heat_risk"], ("Green", "Amber", "Red", "Unknown"))

    def test_input_dataframe_not_mutated(self) -> None:
        orig = pd.DataFrame({
            "timestamp": ["2026-04-01T10:00:00+05:30"],
            "zone_id": [" Z1 "],
            "temperature_c": ["34.0"],
            "relative_humidity_pct": ["50"],
        })
        snap = orig.copy(deep=True)
        _ = ha.process_heat_data(orig)
        pd.testing.assert_frame_equal(orig, snap)


if __name__ == "__main__":
    unittest.main()
