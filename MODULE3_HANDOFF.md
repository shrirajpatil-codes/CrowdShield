# CrowdShield Module 3: Risk Engine

Prototype. Rules and thresholds are illustrative, not validated safety standards.

## Files
| File | Purpose |
|---|---|
| risk_engine.py | Configuration, rules and `assess_risk()` |
| risk_engine_demo.py | Standalone Streamlit demo |
| test_risk_engine.py | Unit tests |
| sample_risk_data.py | Synthetic inputs |

No new dependencies.

## Use
    assess_risk(crowd, heat, snapshot, config=None)
- `crowd`: `process_video()` result (preferred) or `crowd_detection.to_dashboard_data()`.
- `heat`: `process_heat_data()` result (preferred). The dashboard form has no time or Heat Index.
- `snapshot`: ISO 8601. The caller asserts the crowd data describes this moment.

## Output
- `assessment_timestamp`
- `summary`: overall_risk, zones_assessed, counts, incomplete_zones, issues
- `zones[]`: zone_id, zone_name, people_count, area_sqm, density, temperature, humidity,
  heat_index, crowd_risk, heat_risk, combined_risk, risk_score (null if incomplete),
  risk_factors[], recommended_actions[], data_quality {complete, issues[], heat_reading_time}
- `alerts[]`: alert_id, severity, zone_id, reason, action (the recommended action)

Levels: Green, Amber, Red, Unknown.

## Rules (edit DEFAULT_CONFIG)
1. Crowd level comes from density only. Heat level comes from Module 2's Heat Index band.
2. Points: Green 0, Amber 50, Red 100. Score = 0.6 crowd + 0.4 heat, +10 if both elevated.
3. Score below 20 Green, 20 to below 60 Amber, 60+ Red. Never below the worse component.
4. A missing side gives no score. Known Amber/Red is kept as a minimum; otherwise Unknown.
5. Valid readings below the Heat Index range count as low heat, and this is noted.
6. Heat readings over 60 minutes old, or after the snapshot, are not scored.
7. WBGT is never calculated and is not used in scoring.
8. A timestamp without a timezone is assumed to share the other timestamp's timezone.

## Later integration with Module 4 (not done yet)
`get_dashboard_data()` can take `result["zones"]` and `result["alerts"]`. Before that:
- app.py replaces a `combined_risk` of "Unknown" with its own calculation.
- app.py ignores data_quality, risk_score, factors, and heat_index.
- History and predictions must come from elsewhere; this module makes no predictions.
- All modules need the same zone_id for the same physical area.
