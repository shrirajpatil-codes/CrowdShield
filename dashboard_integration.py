
"""CrowdShield integration layer for Modules 1, 2 and 3."""

from datetime import datetime, timedelta

from risk_engine import assess_risk


def build_dashboard_data(crowd_result, heat_result, snapshot):
    """
    Combine native outputs from Modules 1, 2 and 3.

    snapshot must be an ISO 8601 timestamp with a timezone.
    It represents the moment described by the final processed video frame.
    """

    if not isinstance(crowd_result, dict):
        raise ValueError("Valid Module 1 crowd results are required.")

    if not isinstance(heat_result, dict):
        raise ValueError("Valid Module 2 heat results are required.")

    try:
        snapshot_dt = datetime.fromisoformat(
            str(snapshot).replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise ValueError("Invalid assessment snapshot.") from exc

    if snapshot_dt.tzinfo is None:
        raise ValueError("Snapshot must include a timezone offset.")

    if "zone_results" not in crowd_result:
        raise ValueError("Module 1 zone results are missing.")

    if "history" not in heat_result:
        raise ValueError("Module 2 timestamped history is missing.")

    # Module 3 is the single source of truth for combined risk.
    assessment = assess_risk(
        crowd=crowd_result,
        heat=heat_result,
        snapshot=snapshot_dt.isoformat(),
    )

    # Convert video-relative crowd history into ISO timestamps.
    # The final processed video frame is assigned the assessment snapshot.
    video_end_seconds = float(crowd_result.get("timestamp", 0))
    video_start = snapshot_dt - timedelta(seconds=video_end_seconds)

    crowd_history = []

    for record in crowd_result.get("density_history", []):
        elapsed = float(record["timestamp"])

        crowd_history.append({
            "timestamp": (
                video_start + timedelta(seconds=elapsed)
            ).isoformat(),
            "zone_id": record["zone_id"],
            "density": record["density"],
        })

    return {
        "mode": "integrated",
        "updated_at": snapshot_dt.isoformat(),

        # Module 3 results
        "zones": assessment["zones"],
        "alerts": assessment["alerts"],
        "risk_summary": assessment["summary"],
        "risk_assessment": assessment,

        # Module 1 history
        "history": crowd_history,

        # Module 2 history and metadata
        "heat_history": heat_result.get("history", []),
        "heat_metadata": {
            "source": heat_result.get("source"),
            "data_type": heat_result.get("data_type"),
            "location": heat_result.get("location"),
            "limitations": heat_result.get("limitations", []),
            "data_quality": heat_result.get("data_quality", {}),
        },

        # Module 3 does not generate predictions.
        "predictions": [],
    }
