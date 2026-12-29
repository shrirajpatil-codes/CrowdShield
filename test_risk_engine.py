import unittest

import crowd_detection as cd
import risk_engine as re_
import sample_risk_data as sample

NOW = sample.SNAPSHOT
LOW, HOT = (24.0, 60), (38.0, 70)


def run(people=10, reading=LOW, snapshot=NOW, area=20.0, config=None):
    result = re_.assess_risk(sample.crowd_data((people,), area),
                             sample.heat_data((reading,)), snapshot, config=config)
    return result["zones"][0], result


class RiskEngineTests(unittest.TestCase):
    def test_low_crowd_low_heat(self):
        zone, result = run()
        self.assertEqual((zone["combined_risk"], zone["risk_score"]), ("Green", 0))
        self.assertEqual(result["alerts"], [])

    def test_high_crowd_low_heat(self):
        zone, _ = run(people=110)
        self.assertEqual((zone["crowd_risk"], zone["heat_risk"], zone["combined_risk"]),
                         ("Red", "Green", "Red"))

    def test_low_crowd_high_heat(self):
        zone, _ = run(reading=HOT)
        self.assertEqual((zone["heat_risk"], zone["combined_risk"], zone["risk_score"]),
                         ("Red", "Red", 60))

    def test_high_crowd_high_heat(self):
        zone, result = run(110, HOT)
        self.assertEqual(zone["risk_score"], 100)
        self.assertIn(re_.BOTH_ACTION, result["alerts"][0]["action"])

    def test_two_amber_components_escalate(self):
        zone, _ = run(84, (31.0, 60))
        self.assertEqual((zone["crowd_risk"], zone["heat_risk"], zone["combined_risk"]),
                         ("Amber", "Amber", "Red"))

    def test_density_boundaries_and_no_double_count(self):
        self.assertEqual([run(n)[0]["crowd_risk"] for n in (79, 80, 99, 100)],
                         ["Green", "Amber", "Amber", "Red"])
        self.assertEqual(run(84)[0]["risk_score"], 30)

    def test_missing_crowd_data(self):
        result = re_.assess_risk(None, sample.heat_data((LOW,)), NOW)
        self.assertEqual(result["zones"][0]["combined_risk"], "Unknown")
        self.assertEqual(result["summary"]["overall_risk"], "Unknown")

    def test_missing_heat_data(self):
        for people, expected in ((10, "Unknown"), (84, "Amber"), (110, "Red")):
            zone = re_.assess_risk(sample.crowd_data((people,)), None, NOW)["zones"][0]
            self.assertEqual((zone["combined_risk"], zone["risk_score"]), (expected, None))

    def test_invalid_values(self):
        for people, area in ((-1, 20), (2.5, 20), ("x", 20), (True, 20), (5, 0),
                             (5, float("nan"))):
            self.assertEqual(run(people, area=area)[0]["crowd_risk"], "Unknown")
        for reading in ((None, 60), (30, 140), (99, 50)):
            self.assertEqual(run(reading=reading)[0]["heat_risk"], "Unknown")
        with self.assertRaises(ValueError):
            run(snapshot="yesterday")

    def test_stale_and_future_readings(self):
        for snapshot in ("2026-04-01T16:00:00+05:30", "2026-04-01T13:00:00+05:30"):
            zone, _ = run(snapshot=snapshot)
            self.assertEqual(zone["combined_risk"], "Unknown")

    def test_invalid_latest_heat_reading_is_not_replaced_by_older_reading(self):
        heat = {"history": [
            {"zone_id": "Z1", "zone_name": "Main Entrance",
             "timestamp": "2026-04-01T13:40:00+05:30",
             "temperature_c": 24.0, "relative_humidity_pct": 60},
            {"zone_id": "Z1", "zone_name": "Main Entrance",
             "timestamp": "2026-04-01T13:55:00+05:30",
             "temperature_c": None, "relative_humidity_pct": 60},
        ]}
        zone = re_.assess_risk(sample.crowd_data((10,)), heat, NOW)["zones"][0]
        self.assertEqual(zone["heat_risk"], "Unknown")
        self.assertIsNone(zone["heat_index"])
        issues = " ".join(zone["data_quality"]["issues"])
        self.assertIn("selected latest heat reading", issues)
        self.assertIn("Older heat readings were not substituted", issues)
        self.assertEqual(zone["data_quality"]["heat_reading_time"],
                         "2026-04-01T13:55:00+05:30")

    def test_latest_valid_heat_reading_is_selected(self):
        heat = {"history": [
            {"zone_id": "Z1", "zone_name": "Main Entrance",
             "timestamp": "2026-04-01T13:40:00+05:30",
             "temperature_c": None, "relative_humidity_pct": 60},
            {"zone_id": "Z1", "zone_name": "Main Entrance",
             "timestamp": "2026-04-01T13:55:00+05:30",
             "temperature_c": 24.0, "relative_humidity_pct": 60},
        ]}
        zone = re_.assess_risk(sample.crowd_data((10,)), heat, NOW)["zones"][0]
        self.assertEqual(zone["heat_risk"], "Green")
        self.assertEqual(zone["temperature"], 24.0)
        self.assertEqual(zone["data_quality"]["heat_reading_time"],
                         "2026-04-01T13:55:00+05:30")

    def test_naive_snapshot_is_flagged(self):
        zone, _ = run(snapshot="2026-04-01T14:00:00")
        self.assertIn("timezone", " ".join(zone["data_quality"]["issues"]))

    def test_mismatched_zone_ids(self):
        heat = sample.heat_data((LOW,))
        for row in heat["history"]:
            row["zone_id"] = "Z9"
        result = re_.assess_risk(sample.crowd_data((10,)), heat, NOW)
        self.assertEqual([z["zone_id"] for z in result["zones"]], ["Z1", "Z9"])
        self.assertEqual(result["summary"]["incomplete_zones"], 2)

    def test_duplicate_zone_ids(self):
        crowd = sample.crowd_data((10,))
        crowd["zone_results"] *= 2
        heat = sample.heat_data((LOW,))
        heat["history"] *= 2
        zone = re_.assess_risk(crowd, heat, NOW)["zones"][0]
        self.assertEqual((zone["crowd_risk"], zone["heat_risk"]), ("Unknown", "Unknown"))

    def test_empty_inputs(self):
        result = re_.assess_risk({}, {}, NOW)
        self.assertEqual((result["zones"], result["alerts"]), ([], []))
        self.assertEqual(result["summary"]["overall_risk"], "Unknown")

    def test_alerts_sorted_and_compatible(self):
        result = re_.assess_risk(sample.crowd_data(), sample.heat_data(), NOW)
        self.assertEqual([a["severity"] for a in result["alerts"]], ["Red", "Amber", "Amber", "Unknown"])
        for alert in result["alerts"]:
            self.assertEqual(set(alert), {"alert_id", "severity", "zone_id", "reason", "action"})
            self.assertTrue(alert["reason"] and alert["action"])

    def test_output_structure(self):
        zone, result = run()
        self.assertEqual(set(result), {"assessment_timestamp", "summary", "zones", "alerts"})
        self.assertEqual(set(zone), {
            "zone_id", "zone_name", "people_count", "area_sqm", "density", "temperature",
            "humidity", "heat_index", "crowd_risk", "heat_risk", "combined_risk",
            "risk_score", "risk_factors", "recommended_actions", "data_quality"})

    def test_valid_custom_configuration(self):
        zone, _ = run(config={"crowd_weight": 0.7, "heat_weight": 0.3})
        self.assertEqual(zone["combined_risk"], "Green")

    def test_invalid_configurations_rejected(self):
        invalid_configs = [
            {"crowd_weight": 0.8},
            {"crowd_weight": -0.1, "heat_weight": 1.1},
            {"crowd_weight": True},
            {"amber_min_score": 70, "red_min_score": 60},
            {"red_min_score": 101},
            {"both_elevated_bonus": -1},
            {"both_elevated_bonus": float("nan")},
            {"max_reading_age_min": -5},
            {"max_reading_age_min": float("inf")},
            {"level_points": {"Green": 0, "Amber": 100, "Red": 50}},
            {"level_points": {"Green": 0, "Amber": 50}},
            {"unexpected_setting": 1},
        ]
        for config in invalid_configs:
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    re_.assess_risk(sample.crowd_data((10,)),
                                    sample.heat_data((LOW,)), NOW, config=config)

    def test_non_dictionary_config_rejected(self):
        with self.assertRaises(ValueError):
            re_.assess_risk(sample.crowd_data((10,)), sample.heat_data((LOW,)), NOW,
                            config=[("crowd_weight", 0.6)])

    def test_real_module_outputs_and_bridges(self):
        zones = [{"zone_id": "Z1", "zone_name": "Main Entrance", "x1": 0, "y1": 0,
                  "x2": 1, "y2": 1, "area_sqm": 20}]
        crowd = {"zone_results": cd.calculate_zone_density([(0, 0, 10, 10)], 100, 100, zones)}
        zone = re_.assess_risk(crowd, sample.heat_data((LOW,)), NOW)["zones"][0]
        self.assertEqual((zone["people_count"], zone["combined_risk"]), (1, "Green"))
        bridged = sample.ha.to_dashboard_data(sample.heat_data((LOW,)))
        zone = re_.assess_risk(crowd, bridged, NOW)["zones"][0]
        self.assertEqual(zone["combined_risk"], "Green")
        self.assertIn("age cannot be verified", " ".join(zone["data_quality"]["issues"]))


if __name__ == "__main__":
    unittest.main()
