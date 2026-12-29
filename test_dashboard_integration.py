
import unittest
import sample_risk_data as sample
from datetime import datetime, timezone
from dashboard_integration import build_dashboard_data


class DashboardIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.snapshot = datetime.now(timezone.utc).isoformat()

        self.crowd_result = {
            "timestamp": 10,
            "zone_results": [
                {
                    "zone_id": "Z1",
                    "zone_name": "Zone 1",
                    "people_count": 20,
                    "area_sqm": 20,
                    "density": 1.0,
                    "risk_level": "Green",
                }
            ],
            "density_history": [
                {
                    "timestamp": 5,
                    "zone_id": "Z1",
                    "density": 0.8,
                },
                {
                    "timestamp": 10,
                    "zone_id": "Z1",
                    "density": 1.0,
                },
            ],
        }

        self.heat_result = {
            "source": "test",
            "data_type": "historical",
            "location": "Test location",
            "limitations": [],
            "data_quality": {},
            "history": [
                {
                    "timestamp": self.snapshot,
                    "zone_id": "Z1",
                    "zone_name": "Zone 1",
                    "temperature_c": 25,
                    "relative_humidity_pct": 40,
                    "heat_index_c": 25,
                    "heat_status": "Green",
                }
            ],
        }

    def test_builds_integrated_dashboard_data(self):
        result = build_dashboard_data(
            self.crowd_result,
            self.heat_result,
            self.snapshot,
        )

        self.assertEqual(result["mode"], "integrated")
        self.assertIn("zones", result)
        self.assertIn("alerts", result)
        self.assertIn("risk_summary", result)
        self.assertIn("risk_assessment", result)
        self.assertEqual(len(result["zones"]), 1)

    def test_preserves_module3_combined_risk(self):
        result = build_dashboard_data(
            self.crowd_result,
            self.heat_result,
            self.snapshot,
        )

        expected = result["risk_assessment"]["zones"][0]["combined_risk"]
        actual = result["zones"][0]["combined_risk"]

        self.assertEqual(actual, expected)

    def test_converts_crowd_history_timestamps(self):
        result = build_dashboard_data(
            self.crowd_result,
            self.heat_result,
            self.snapshot,
        )

        self.assertEqual(len(result["history"]), 2)

        for record in result["history"]:
            datetime.fromisoformat(record["timestamp"])

    def test_rejects_snapshot_without_timezone(self):
        with self.assertRaises(ValueError):
            build_dashboard_data(
                self.crowd_result,
                self.heat_result,
                "2026-12-29T12:00:00",
            )

    def test_rejects_missing_crowd_results(self):
        with self.assertRaises(ValueError):
            build_dashboard_data(
                None,
                self.heat_result,
                self.snapshot,
            )

    def test_rejects_missing_heat_history(self):
        invalid_heat = {"zone_results": []}

        with self.assertRaises(ValueError):
            build_dashboard_data(
                self.crowd_result,
                invalid_heat,
                self.snapshot,
            )

    def build_risk_scenario(self, people, reading):
        snapshot = sample.SNAPSHOT

        crowd_result = sample.crowd_data(
            (people,),
            area=20.0,
        )

        heat_result = sample.heat_data(
            (reading,),
            timestamp=snapshot,
        )

        return build_dashboard_data(
            crowd_result,
            heat_result,
            snapshot,
        )

    def test_green_risk_reaches_dashboard(self):
        result = self.build_risk_scenario(
            10,
            (24.0, 60),
        )

        self.assertEqual(
            result["zones"][0]["combined_risk"],
            "Green",
        )

    def test_amber_risk_reaches_dashboard(self):
        result = self.build_risk_scenario(
            84,
            (24.0, 60),
        )

        self.assertEqual(
            result["zones"][0]["combined_risk"],
            "Amber",
        )

    def test_red_risk_and_alerts_reach_dashboard(self):
        result = self.build_risk_scenario(
            110,
            (38.0, 70),
        )

        self.assertEqual(
            result["zones"][0]["combined_risk"],
            "Red",
        )

        self.assertEqual(
            result["alerts"],
            result["risk_assessment"]["alerts"],
        )

        self.assertTrue(result["alerts"])

if __name__ == "__main__":
    unittest.main()
