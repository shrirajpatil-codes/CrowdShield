"""CrowdShield Module 3: rule-based combined crowd and heat risk (prototype).

assess_risk(crowd, heat, snapshot, config=None) -> dict
  crowd    : crowd_detection.process_video() result ("zone_results") or
             crowd_detection.to_dashboard_data() result ("zones")
  heat     : heat_analysis.process_heat_data() result (preferred) or
             heat_analysis.to_dashboard_data() result
  snapshot : ISO 8601 string or datetime that the assessment refers to
Time assumption: Module 1 only knows video time, so the caller asserts that the
crowd data describes the scene at `snapshot`.
"""
import math
from datetime import datetime

import crowd_detection as cd
import heat_analysis as ha

# ---------------- CONFIGURATION: ILLUSTRATIVE PROTOTYPE RULES ----------------
# Not scientifically validated and not official safety standards.
# Crowd bands come from crowd_detection.classify_density (Amber 4, Red 5 people/m2).
# Heat bands come from heat_analysis (Heat Index: Amber 32 C, Red 39 C).
DEFAULT_CONFIG = {
    "level_points": {"Green": 0, "Amber": 50, "Red": 100},
    "crowd_weight": 0.6,
    "heat_weight": 0.4,
    "both_elevated_bonus": 10,   # crowd AND heat at Amber or worse
    "amber_min_score": 20,
    "red_min_score": 60,
    "max_reading_age_min": 60,   # older heat readings are stale
}
RANK = {"Unknown": 0, "Green": 1, "Amber": 2, "Red": 3}
ACTIONS = {
    "crowd": {"Amber": "Monitor the zone and prepare to control entry.",
              "Red": "Review entry flow, control gate access and open alternative routes."},
    "heat": {"Amber": "Check water points, shade and cooling.",
             "Red": "Provide cooling support and put medical staff on readiness."},
}
BOTH_ACTION = "Escalate to the event safety team."
GREEN_ACTION = "Continue routine monitoring."
DATA_ACTION = "Restore or verify the data, and check the zone in person."


def _number(value, low, high):
    """Return value as a float if it is a finite number within [low, high]."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and low <= number <= high else None


def _time(value):
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _index(records, label, issues):
    """Group records by zone_id."""
    groups = {}
    for record in records or []:
        zid = str(record.get("zone_id") or "").strip() if isinstance(record, dict) else ""
        if zid:
            groups.setdefault(zid, []).append(record)
        else:
            issues.append(f"A {label} record without a zone_id was ignored.")
    return groups


def _crowd(records, notes):
    out = {"zone_name": None, "people_count": None, "area_sqm": None,
           "density": None, "level": "Unknown"}
    if len(records) != 1:
        notes.append("Duplicate crowd records for this zone_id." if records
                     else "Crowd data is missing.")
        return out
    record = records[0]
    people = _number(record.get("people_count"), 0, 1e7)
    area = _number(record.get("area_sqm"), 1e-9, 1e9)
    out["zone_name"] = record.get("zone_name")
    if people is None or not people.is_integer():
        notes.append("Invalid or missing people_count.")
        people = None
    if area is None:
        notes.append("Invalid or missing area_sqm.")
    out.update(people_count=None if people is None else int(people), area_sqm=area)
    if people is None or area is None:
        return out
    out["density"] = round(people / area, 2)
    out["level"] = cd.classify_density(out["density"])  # density is scored once
    if record.get("risk_level") not in (None, out["level"]):
        notes.append("Supplied crowd risk_level disagrees with density; density was used.")
    return out


def _reading_at(records, snapshot, max_age, notes):
    """Latest timestamped reading at or before the snapshot; returns (row, usable)."""
    dated, assumed = [], False
    for record in records:
        stamp = _time(record.get("timestamp"))
        if stamp is None:
            continue
        reference = snapshot
        if (stamp.tzinfo is None) != (reference.tzinfo is None):
            assumed = True  # borrow the known timezone for the naive side
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=reference.tzinfo)
            else:
                reference = reference.replace(tzinfo=stamp.tzinfo)
        age = (reference - stamp).total_seconds() / 60
        if age >= 0:
            dated.append((age, record))
    if assumed:
        notes.append("A timestamp had no timezone; assumed to match the other one.")
    if not dated:
        notes.append("No heat reading at or before the assessment time.")
        return None, False
    youngest = min(age for age, _ in dated)
    matches = [r for age, r in dated if age == youngest]
    if len(matches) > 1:
        notes.append("Duplicate heat readings for this zone_id and time.")
        return None, False
    if youngest > max_age:
        notes.append(f"Heat reading is stale ({youngest:.0f} min old); not scored.")
        return matches[0], False
    return matches[0], True


def _heat(records, has_history, snapshot, config, notes):
    out = {"zone_name": None, "temperature": None, "humidity": None,
           "heat_index": None, "level": "Unknown", "reading_time": None}
    if not records:
        notes.append("Heat data is missing.")
        return out
    if has_history:
        record, usable = _reading_at(records, snapshot, config["max_reading_age_min"], notes)
    elif len(records) == 1:
        record, usable = records[0], True
        notes.append("Heat input has no timestamp; reading age cannot be verified.")
    else:
        notes.append("Duplicate heat records for this zone_id.")
        return out
    if record is None:
        return out
    temp = record.get("temperature_c", record.get("temperature"))
    humidity = record.get("relative_humidity_pct", record.get("humidity"))
    temp, humidity = _number(temp, -50, 60), _number(humidity, 0, 100)
    out.update(zone_name=record.get("zone_name"), temperature=temp, humidity=humidity,
               reading_time=record.get("timestamp"))
    if temp is None or humidity is None:
        notes.append("Invalid or missing temperature or humidity in the selected latest heat reading.")
        if has_history:
            notes.append("Older heat readings were not substituted for the invalid latest reading.")
        return out
    computed = ha.calculate_heat_index(temp, humidity)
    out["heat_index"] = computed["heat_index_c"]
    supplied = record.get("heat_status", record.get("heat_risk"))
    if not usable:
        return out
    if supplied in ("Green", "Amber", "Red"):
        out["level"] = supplied
    elif computed["applicable"]:
        out["level"] = ha.classify_heat_status(computed["heat_index_c"])
    elif "below NWS" in computed["method"]:
        out["level"] = "Green"
        notes.append("Heat Index not applicable (below its range); treated as low heat.")
    else:
        notes.append("Heat Index unavailable for these values.")
    return out


def _combine(crowd, heat, config):
    """Return (combined_level, score_or_None, factors)."""
    factors = []
    if crowd["level"] != "Unknown":
        factors.append(f"Crowd {crowd['level']}: estimated {crowd['density']:.2f} people/m².")
    if heat["level"] != "Unknown":
        value = heat["heat_index"]
        detail = f"Heat Index {value:.1f} °C" if value is not None else "Heat Index not applied"
        factors.append(f"Heat {heat['level']}: {detail}.")
    levels = [crowd["level"], heat["level"]]
    worst = max(levels, key=RANK.get)
    if "Unknown" in levels:
        factors.append("Assessment is incomplete.")
        # a known hazard is kept as a minimum; incomplete data is never Green
        return (worst if worst in ("Amber", "Red") else "Unknown"), None, factors
    points = config["level_points"]
    score = (config["crowd_weight"] * points[crowd["level"]]
             + config["heat_weight"] * points[heat["level"]])
    if min(RANK[level] for level in levels) >= RANK["Amber"]:
        score += config["both_elevated_bonus"]
        factors.append("Crowd and heat are both elevated (bonus applied).")
    minimum = {"Green": 0, "Amber": config["amber_min_score"], "Red": config["red_min_score"]}
    if score < minimum[worst]:
        score = minimum[worst]
        factors.append(f"Score raised: combined risk is never below a {worst} component.")
    score = round(min(score, 100), 1)
    level = ("Red" if score >= config["red_min_score"]
             else "Amber" if score >= config["amber_min_score"] else "Green")
    return level, score, factors


def _actions(crowd_level, heat_level, combined):
    actions = [ACTIONS[kind][level] for kind, level in
               (("crowd", crowd_level), ("heat", heat_level)) if level in ("Amber", "Red")]
    if combined == "Red" and len(actions) == 2:
        actions.append(BOTH_ACTION)
    if "Unknown" in (crowd_level, heat_level):
        actions.append(DATA_ACTION)
    return actions or [GREEN_ACTION]


def _validated_config(config):
    """Merge and validate prototype scoring configuration before assessment."""
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ValueError("config must be a dictionary.")

    unknown = set(config) - set(DEFAULT_CONFIG)
    if unknown:
        raise ValueError("Unknown configuration key(s): " + ", ".join(sorted(unknown)))

    merged = {**DEFAULT_CONFIG, **config}
    points = merged.get("level_points")
    if not isinstance(points, dict) or set(points) != {"Green", "Amber", "Red"}:
        raise ValueError("level_points must contain exactly Green, Amber and Red.")
    point_values = {}
    for level in ("Green", "Amber", "Red"):
        value = _number(points[level], 0, 100)
        if value is None:
            raise ValueError(f"level_points[{level!r}] must be a finite number from 0 to 100.")
        point_values[level] = value
    if not point_values["Green"] < point_values["Amber"] < point_values["Red"]:
        raise ValueError("level_points must increase from Green to Amber to Red.")
    merged["level_points"] = point_values

    for key in ("crowd_weight", "heat_weight"):
        value = _number(merged[key], 0, 1)
        if value is None:
            raise ValueError(f"{key} must be a finite number from 0 to 1.")
        merged[key] = value
    if not math.isclose(merged["crowd_weight"] + merged["heat_weight"], 1.0,
                        rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("crowd_weight and heat_weight must add up to 1.")

    for key in ("amber_min_score", "red_min_score"):
        value = _number(merged[key], 0, 100)
        if value is None:
            raise ValueError(f"{key} must be a finite number from 0 to 100.")
        merged[key] = value
    if merged["amber_min_score"] >= merged["red_min_score"]:
        raise ValueError("amber_min_score must be lower than red_min_score.")

    bonus = _number(merged["both_elevated_bonus"], 0, 100)
    if bonus is None:
        raise ValueError("both_elevated_bonus must be a finite number from 0 to 100.")
    merged["both_elevated_bonus"] = bonus

    age = _number(merged["max_reading_age_min"], 0, 1e6)
    if age is None:
        raise ValueError("max_reading_age_min must be a finite non-negative number.")
    merged["max_reading_age_min"] = age
    return merged


def assess_risk(crowd, heat, snapshot, config=None):
    config = _validated_config(config)
    when = _time(snapshot)
    if when is None:
        raise ValueError("snapshot must be an ISO 8601 date and time.")
    crowd, heat = crowd or {}, heat or {}
    issues = []
    crowd_records = crowd.get("zone_results", crowd.get("zones"))
    has_history = bool(heat.get("history"))
    # A native Module 2 result without history must not fall back to untimed use
    heat_records = heat["history"] if has_history else heat.get("zones", heat.get("zone_results"))
    has_history = has_history or "zone_results" in heat
    crowd_by_id = _index(crowd_records, "crowd", issues)
    heat_by_id = _index(heat_records, "heat", issues)
    if not crowd_by_id:
        issues.append("No crowd data was provided.")
    if not heat_by_id:
        issues.append("No heat data was provided.")
    issues += [f"Module 2: {e}" for e in (heat.get("data_quality") or {}).get("errors", [])]

    zones, alerts = [], []
    for zid in sorted(set(crowd_by_id) | set(heat_by_id)):
        notes = []
        c = _crowd(crowd_by_id.get(zid, []), notes)
        h = _heat(heat_by_id.get(zid, []), has_history, when, config, notes)
        if c["zone_name"] and h["zone_name"] and c["zone_name"] != h["zone_name"]:
            notes.append(f"Zone names differ: '{c['zone_name']}' and '{h['zone_name']}'. "
                         "Confirm both are the same physical area.")
        level, score, factors = _combine(c, h, config)
        actions = _actions(c["level"], h["level"], level)
        name = c["zone_name"] or h["zone_name"] or zid
        zones.append({
            "zone_id": zid, "zone_name": name, "people_count": c["people_count"],
            "area_sqm": c["area_sqm"], "density": c["density"],
            "temperature": h["temperature"], "humidity": h["humidity"],
            "heat_index": h["heat_index"], "crowd_risk": c["level"],
            "heat_risk": h["level"], "combined_risk": level, "risk_score": score,
            "risk_factors": factors, "recommended_actions": actions,
            "data_quality": {"complete": "Unknown" not in (c["level"], h["level"]),
                             "issues": notes, "heat_reading_time": h["reading_time"]},
        })
        if level != "Green":
            alerts.append({"alert_id": f"R-{zid}-{level}", "severity": level, "zone_id": zid,
                           "reason": " ".join(factors[:-1] if level == "Unknown" else factors)
                           + (" " + " ".join(notes) if score is None else ""),
                           "action": " ".join(actions)})

    alerts.sort(key=lambda a: -RANK[a["severity"]])
    counts = {level: sum(z["combined_risk"] == level for z in zones) for level in RANK}
    overall = ("Red" if counts["Red"] else "Amber" if counts["Amber"]
               else "Unknown" if counts["Unknown"] or not zones else "Green")
    return {
        "assessment_timestamp": when.isoformat(),
        "summary": {"overall_risk": overall, "zones_assessed": len(zones),
                    "counts": counts,
                    "incomplete_zones": sum(not z["data_quality"]["complete"] for z in zones),
                    "issues": issues},
        "zones": zones,
        "alerts": alerts,
    }
