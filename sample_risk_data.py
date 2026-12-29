"""SYNTHETIC demonstration inputs for Module 3. Not real observations."""
import pandas as pd

import heat_analysis as ha

SNAPSHOT = "2026-04-01T14:00:00+05:30"
ZONES = {"Z1": "Main Entrance", "Z2": "Central Passage", "Z3": "Stage Front",
         "Z4": "Exit Corridor"}


def crowd_data(people=(104, 30, 82, 40), area=20.0):
    """Shaped like crowd_detection.process_video()['zone_results']."""
    return {"zone_results": [
        {"zone_id": zid, "zone_name": name, "people_count": count, "area_sqm": area}
        for (zid, name), count in zip(ZONES.items(), people)]}


def heat_data(readings=((36.0, 65), (31.0, 60), (24.0, 60)), timestamp=SNAPSHOT):
    """Run synthetic readings through Module 2. Z4 has none, on purpose."""
    rows = [{"timestamp": timestamp, "zone_id": zid, "zone_name": name,
             "temperature_c": temp, "relative_humidity_pct": rh,
             "source": "CrowdShield synthetic sample", "data_type": "synthetic"}
            for (zid, name), (temp, rh) in zip(ZONES.items(), readings)]
    return ha.process_heat_data(pd.DataFrame(rows))
