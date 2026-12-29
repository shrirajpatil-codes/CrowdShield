"""Standalone Streamlit demo for Module 3 (synthetic data only)."""
import pandas as pd
import streamlit as st

import risk_engine as re_
import sample_risk_data as sample

ICONS = {"Green": "🟢", "Amber": "🟠", "Red": "🔴", "Unknown": "⚪"}


def tag(level):
    return f"{ICONS[level]} {level}"


st.set_page_config(page_title="CrowdShield Risk Engine", layout="wide")
st.title("CrowdShield: Risk Engine")
st.warning("DEMONSTRATION: synthetic data and illustrative thresholds. "
           "Not live readings and not official safety standards.")
snapshot = st.text_input("Assessment time (ISO 8601)", sample.SNAPSHOT,
                         help="Crowd data is assumed to describe this moment.")
if st.button("Run risk assessment", type="primary"):
    try:
        st.session_state.result = re_.assess_risk(
            sample.crowd_data(), sample.heat_data(), snapshot)
    except ValueError as exc:
        st.session_state.result = None
        st.error(str(exc))

result = st.session_state.get("result")
if result:
    summary = result["summary"]
    st.subheader("Summary")
    st.caption(f"Assessment time: {result['assessment_timestamp']}")
    a, b, c, d = st.columns(4)
    a.metric("Overall risk", tag(summary["overall_risk"]))
    b.metric("Red zones", summary["counts"]["Red"])
    c.metric("Amber zones", summary["counts"]["Amber"])
    d.metric("Incomplete zones", summary["incomplete_zones"])
    for issue in summary["issues"]:
        st.warning(issue)

    st.subheader("Zone results")
    table = pd.DataFrame(result["zones"])
    for column in ("crowd_risk", "heat_risk", "combined_risk"):
        table[column] = table[column].map(tag)
    st.dataframe(table.drop(columns=["risk_factors", "recommended_actions",
                                     "data_quality"]), hide_index=True)

    st.subheader("Alerts and recommended actions")
    if not result["alerts"]:
        st.info("No alerts.")
    for alert in result["alerts"]:
        with st.container(border=True):
            st.markdown(f"**{tag(alert['severity'])}: {alert['zone_id']}**")
            st.write(alert["reason"])
            st.write(f"Action: {alert['action']}")

    st.subheader("Contributing factors and data quality")
    for zone in result["zones"]:
        with st.expander(f"{zone['zone_id']} {zone['zone_name']}: {tag(zone['combined_risk'])}"):
            for line in zone["risk_factors"] + zone["data_quality"]["issues"]:
                st.write(line)
