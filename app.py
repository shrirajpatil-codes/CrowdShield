"""CrowdShield - Module 4: Response Dashboard (runs on DEMONSTRATION DATA)."""
from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_inputs import render_dashboard_inputs
from dashboard_integration import build_dashboard_data

COLORS = {"Green": "#15803d", "Amber": "#b45309", "Red": "#b91c1c", "Unknown": "#64748b"}
RANK = {"Unknown": 0, "Green": 1, "Amber": 2, "Red": 3}
NAVY = "#102a43"
ZONE_COLUMNS = ["zone_id", "zone_name", "people_count", "area_sqm",
                "temperature", "humidity", "heat_risk", "combined_risk"]


# ---------------- DATA LAYER (replace this section at integration) ----------------
def get_dashboard_data():
    """Supply dashboard data. Currently DEMONSTRATION DATA.

    Returns a dict:
      mode        : "demo" or "live"
      updated_at  : str, time of the readings
      zones       : list of {zone_id, zone_name, people_count, area_sqm,
                    temperature (deg C), humidity (%), heat_risk, combined_risk}
      history     : list of {timestamp (ISO 8601), zone_id, density}
      predictions : same shape as history; may be empty
      alerts      : list of {alert_id (unique), severity, zone_id, reason, action}
    Risk and severity values: "Green", "Amber", "Red" or "Unknown".
    Density and crowd_risk are calculated by the dashboard.
    """
    zone_rows = [
        ("Z1", "Main Entrance", 1560, 300, 34.0, 62, "Amber", "Red"),
        ("Z2", "Central Passage", 880, 200, 35.5, 66, "Red", "Red"),
        ("Z3", "Stage Front", 1750, 500, 33.0, 70, "Amber", "Amber"),
        ("Z4", "Food Court", 720, 400, 31.5, 55, "Green", "Green"),
        ("Z5", "Exit Corridor", 615, 150, 31.0, 58, "Green", "Amber"),
    ]
    past = {
        "Z1": [3.6, 3.8, 4.1, 4.3, 4.6, 4.8, 5.0, 5.2],
        "Z2": [3.5, 3.6, 3.7, 3.9, 4.0, 4.1, 4.25, 4.4],
        "Z3": [3.5, 3.6, 3.5, 3.4, 3.5, 3.6, 3.5, 3.5],
        "Z4": [2.4, 2.3, 2.2, 2.1, 2.0, 1.9, 1.9, 1.8],
        "Z5": [4.0, 4.1, 4.0, 4.1, 4.2, 4.1, 4.1, 4.1],
    }
    future = {"Z1": [5.4, 5.6, 5.7], "Z2": [4.55, 4.7, 4.85], "Z3": [3.5, 3.5, 3.6],
              "Z4": [1.8, 1.7, 1.7], "Z5": [4.1, 4.2, 4.1]}

    def series(values, start):
        times = pd.date_range(start, periods=len(next(iter(values.values()))), freq="5min")
        return [{"timestamp": t.isoformat(), "zone_id": z, "density": d}
                for z, points in values.items() for t, d in zip(times, points)]

    alert_rows = [
        ("A1", "Red", "Z1", "High crowd density (5.20 people/m²).",
         "Review entry flow and control gate access."),
        ("A2", "Red", "Z2", "Combined high-risk conditions: dense crowd and heat.",
         "Escalate to the event safety team."),
        ("A3", "Amber", "Z2", "Increasing congestion.",
         "Monitor the passage and consider rerouting."),
        ("A4", "Amber", "Z3", "Elevated heat conditions.",
         "Consider cooling support and medical readiness."),
        ("A5", "Amber", "Z5", "Crowd density in the Amber band.",
         "Monitor the exit and keep it clear."),
    ]
    return {
        "mode": "demo",
        "updated_at": "Fixed sample snapshot, 18:35",
        "zones": [dict(zip(ZONE_COLUMNS, row)) for row in zone_rows],
        "history": series(past, "2026-01-01 18:00"),
        "predictions": series(future, "2026-01-01 18:40"),
        "alerts": [dict(zip(["alert_id", "severity", "zone_id", "reason", "action"], row))
                   for row in alert_rows],
    }


# ---------------- PROCESSING ----------------
def classify_density(density):
    """Prototype thresholds, not validated safety limits."""
    if pd.isna(density):
        return "Unknown"
    if density >= 5:
        return "Red"
    return "Amber" if density >= 4 else "Green"


def clean_risk(value):
    return value if value in RANK else "Unknown"



def prepare_zones(records, preserve_combined=False):
    df = pd.DataFrame(records).reindex(columns=ZONE_COLUMNS)

    for col in ["people_count", "area_sqm", "temperature", "humidity"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    area = df["area_sqm"].where(df["area_sqm"] > 0, np.nan)
    df["density"] = (df["people_count"] / area).round(2)
    df["crowd_risk"] = df["density"].apply(classify_density)
    df["heat_risk"] = df["heat_risk"].apply(clean_risk)

    if preserve_combined:
        # Module 3 is the single source of combined risk.
        # Preserve Unknown as well as Green, Amber and Red.
        df["combined_risk"] = df["combined_risk"].apply(clean_risk)
    else:
        def combined(row):
            if row["combined_risk"] in ("Green", "Amber", "Red"):
                return row["combined_risk"]

            parts = [row["crowd_risk"], row["heat_risk"]]
            worst = max(parts, key=RANK.get)

            return (
                "Unknown"
                if "Unknown" in parts and worst != "Red"
                else worst
            )

        df["combined_risk"] = df.apply(combined, axis=1)

    return df


def prepare_series(records):
    df = pd.DataFrame(records).reindex(columns=["timestamp", "zone_id", "density"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["density"] = pd.to_numeric(df["density"], errors="coerce")
    return df.dropna().sort_values("timestamp")


def trend(history, zone_id):
    values = history.loc[history["zone_id"] == zone_id, "density"].tail(4)
    if len(values) < 2:
        return "No history"
    change = round(values.iloc[-1] - values.iloc[0], 2)
    if change >= 0.2:
        return f"▲ Increasing (+{change:.2f})"
    if change <= -0.2:
        return f"▼ Decreasing ({change:.2f})"
    return "● Stable"


# ---------------- UI HELPERS ----------------
def html(content):
    st.markdown(content, unsafe_allow_html=True)


def badge(level):
    return f'<span class="badge" style="background:{COLORS[level]}">{level}</span>'


def fmt(value, pattern):
    return "—" if pd.isna(value) else pattern.format(value)


def table(headers, rows):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    html(f'<div class="scroll"><table class="cs"><tr>{head}</tr>{body}</table></div>')


def style_chart(fig, y_title):
    fig.update_layout(template="plotly_white", height=360, yaxis_title=y_title,
                      paper_bgcolor="white", plot_bgcolor="white",
                      font=dict(color=NAVY), margin=dict(l=10, r=10, t=20, b=10),
                      legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig, theme=None)


CSS = """<style>
.stApp {background:#f4f6f8; color:#102a43}
.block-container {max-width:1280px; padding-top:3.5rem}
h1,h2,h3,label {color:#102a43 !important}
.top {background:#102a43; color:white; padding:18px 24px; border-radius:8px;
 display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px}
.top b {font-size:28px}
.demo {background:#fde68a; color:#422006; padding:6px 12px; border-radius:4px; font-weight:700}
.cards {display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin:8px 0}
.card {background:white; border:1px solid #d9e2ec; border-top:4px solid; border-radius:6px; padding:14px 18px}
.card strong {display:block; font-size:32px}
.scroll {overflow-x:auto; margin-bottom:8px}
table.cs {width:100%; border-collapse:collapse; background:white; color:#102a43; font-size:14px}
table.cs th, table.cs td {border:1px solid #d9e2ec; padding:9px 12px; text-align:left}
table.cs th {background:#eaf0f6}
.badge {color:white; padding:3px 10px; border-radius:4px; font-weight:600}
</style>"""


# ---------------- PAGE ----------------

def main():
    st.set_page_config(
        page_title="CrowdShield",
        page_icon="🛡️",
        layout="wide",
    )

    html(CSS)

    with st.sidebar:
        st.header("Dashboard Mode")

        dashboard_mode = st.radio(
            "Choose dashboard mode",
            [
                "Demonstration Data",
                "Integrated Assessment",
            ],
            key="crowdshield_dashboard_mode",
        )

    if dashboard_mode == "Demonstration Data":
        data = get_dashboard_data()

    else:
        inputs = render_dashboard_inputs()

        if inputs is None:
            st.info(
                "Complete both crowd and heat-data processing "
                "to generate an integrated assessment."
            )
            return

        try:
            data = build_dashboard_data(
                crowd_result=inputs["crowd_result"],
                heat_result=inputs["heat_result"],
                snapshot=inputs["snapshot"],
            )
        except (ValueError, TypeError, KeyError) as exc:
            st.error(f"Could not build the integrated assessment: {exc}")
            return

    is_demo = data.get("mode") == "demo"
    is_integrated = data.get("mode") == "integrated"

    zones = prepare_zones(
        data.get("zones", []),
        preserve_combined=is_integrated,
    )

    history = prepare_series(data.get("history", []))
    predictions = prepare_series(data.get("predictions") or [])

    st.session_state.setdefault("acked", set())

    history = prepare_series(data.get("history", []))
    predictions = prepare_series(data.get("predictions") or [])
    st.session_state.setdefault("acked", set())

    label = (
    "DEMO MODE · DEMONSTRATION DATA"
    if is_demo
    else "INTEGRATED ASSESSMENT"
)
    html('<div class="top"><div><b>🛡️ CrowdShield</b><br>Mass Gathering Safety Monitoring</div>'
         f'<div>● Dashboard running &nbsp; <span class="demo">{label}</span></div></div>')
    st.caption(f"{escape(str(data.get('updated_at', 'Time not provided')))}. "
               + ("No cameras, sensors or emergency services are connected." if is_demo else ""))
    if is_integrated:
        metadata = data.get("heat_metadata", {})
        quality = metadata.get("data_quality", {})

        st.caption(
            f"Heat source: {metadata.get('source', 'Not specified')} | "
            f"Data type: {metadata.get('data_type', 'Not specified')} | "
            f"Location: {metadata.get('location', 'Not specified')}"
        )

        if quality.get("warnings"):
            with st.expander(
                f"Heat-data warnings ({len(quality['warnings'])})"
            ):
                for warning in quality["warnings"]:
                    st.warning(warning)

        if quality.get("errors"):
            with st.expander(
                f"Heat-data errors ({len(quality['errors'])})"
            ):
                for error in quality["errors"]:
                    st.error(error)

        risk_summary = data.get("risk_summary", {})

        if risk_summary.get("issues"):
            with st.expander("Risk assessment data-quality issues"):
                for issue in risk_summary["issues"]:
                    st.warning(str(issue))
    if zones.empty:
        st.warning("No zone data available.")
        return

    names = dict(zip(zones["zone_id"], zones["zone_name"]))
    selected = st.multiselect("Zones shown", list(names), default=list(names),
                              format_func=names.get)
    if not selected:
        st.info("Select at least one zone.")
        return
    zones = zones[zones["zone_id"].isin(selected)]
    alerts = sorted((a for a in data.get("alerts", []) if a["zone_id"] in selected),
                    key=lambda a: -RANK[clean_risk(a["severity"])])
    active = [a for a in alerts if a["alert_id"] not in st.session_state.acked]

    cards = [("Total people detected" + (" (sample)" if is_demo else ""),
              f"{zones['people_count'].sum():,.0f}", NAVY),
             ("Monitored zones", len(zones), NAVY),
             ("Critical zones (combined Red)",
              int((zones["combined_risk"] == "Red").sum()), COLORS["Red"]),
             ("Active alerts", len(active), COLORS["Amber"])]
    html('<div class="cards">' + "".join(
        f'<div class="card" style="border-top-color:{c}">{t}<strong>{v}</strong></div>'
        for t, v, c in cards) + "</div>")

    st.subheader("Zone-wise monitoring")
    table(["Zone", "People", "Area (m²)", "Density (people/m²)", "Temp (°C)",
           "Humidity (%)", "Crowd risk", "Combined risk", "Density trend"],
          [[escape(str(z.zone_name)), fmt(z.people_count, "{:,.0f}"),
            fmt(z.area_sqm, "{:,.0f}"), fmt(z.density, "{:.2f}"),
            fmt(z.temperature, "{:.1f}"), fmt(z.humidity, "{:.0f}"),
            badge(z.crowd_risk), badge(z.combined_risk), trend(history, z.zone_id)]
           for z in zones.itertuples()])
    st.caption("Prototype density bands: Green < 4, Amber 4 to < 5, Red ≥ 5 people/m². "
               "These are not universally validated safety limits. "
               "Trend compares the latest reading with up to three readings earlier.")

    st.subheader("Crowd analytics")
    show_pred = st.checkbox("Show predicted values", value=True, disabled=predictions.empty)
    left, right = st.columns([3, 2])
    with left:
        st.markdown("**Density over time** (solid: readings, dashed: predicted)")
        fig = go.Figure()
        palette = ["#1d4ed8", "#7c3aed", "#0f766e", "#64748b", "#be185d"]
        for i, zid in enumerate(names):
            if zid not in selected:
                continue
            past = history[history["zone_id"] == zid]
            color = palette[i % len(palette)]
            fig.add_scatter(x=past["timestamp"], y=past["density"], name=names[zid],
                            mode="lines+markers", line=dict(color=color))
            future = predictions[predictions["zone_id"] == zid]
            if show_pred and not future.empty:
                joined = pd.concat([past.tail(1), future])
                fig.add_scatter(x=joined["timestamp"], y=joined["density"],
                                name=f"{names[zid]} (predicted)",
                                line=dict(color=color, dash="dash"))
        fig.update_xaxes(tickformat="%H:%M")
        style_chart(fig, "people/m²")
    with right:
        st.markdown("**Current density by zone**")
        fig = go.Figure(go.Bar(
            x=zones["zone_name"], y=zones["density"],
            marker_color=zones["crowd_risk"].map(COLORS),
            text=zones["density"], textposition="outside"))
        fig.add_hline(y=4, line_dash="dot", line_color=COLORS["Amber"])
        fig.add_hline(y=5, line_dash="dot", line_color=COLORS["Red"])
        top = zones["density"].max()
        fig.update_yaxes(range=[0, max(6, 0 if pd.isna(top) else top * 1.2)])
        style_chart(fig, "people/m²")

    st.subheader("Heat monitoring")
    table(["Zone", "Temperature (°C)", "Relative humidity (%)", "Heat risk"],
          [[escape(str(z.zone_name)), fmt(z.temperature, "{:.1f}"),
            fmt(z.humidity, "{:.0f}"), badge(z.heat_risk)] for z in zones.itertuples()])
    st.caption("Heat-risk values are supplied by the data source"
               + (" and are illustrative demonstration classifications, not medical thresholds."
                  if is_demo else "."))

    st.subheader("Risk and prediction monitoring")
    cols = st.columns(3)
    for col, key, title in zip(cols, ["crowd_risk", "heat_risk", "combined_risk"],
                               ["Current crowd risk", "Current heat risk", "Combined risk"]):
        worst = max(zones[key], key=RANK.get)
        unknown = int((zones[key] == "Unknown").sum())
        note = f" ({unknown} zone(s) unknown)" if unknown else ""
        col.markdown(f"**{title}** (highest)<br>{badge(worst)}{note}", unsafe_allow_html=True)

    future = predictions[predictions["zone_id"].isin(selected)]
    if future.empty:
        st.info("Prediction data is not available.")
    else:
        last = future.groupby("zone_id").tail(1)
        table(["Zone", "Predicted time", "Predicted density", "Predicted crowd band"],
              [[escape(str(names[p.zone_id])), p.timestamp.strftime("%H:%M"),
                f"{p.density:.2f}", badge(classify_density(round(p.density, 2)))]
               for p in last.itertuples()])
        if is_demo:
            st.caption("Predictions are static sample values, not output from an AI model.")

    st.subheader("Alerts and recommended actions")
    if not alerts:
        st.info("No alerts for the selected zones.")
    for a in alerts:
        done = a["alert_id"] in st.session_state.acked
        with st.container(border=True):
            info, action = st.columns([5, 1], vertical_alignment="center")
            info.markdown(
                f"{badge(clean_risk(a['severity']))} &nbsp; <b>{escape(str(names[a['zone_id']]))}</b>"
                f"<br>Reason: {escape(a['reason'])}<br>Suggested action: {escape(a['action'])}",
                unsafe_allow_html=True)
            action.button("Acknowledged" if done else "Acknowledge",
                          key=f"ack_{a['alert_id']}", disabled=done,
                          on_click=st.session_state.acked.add, args=(a["alert_id"],))
    st.caption("Acknowledging only marks an alert as seen in this browser session. "
               "It does not notify anyone or perform any action.")


if __name__ == "__main__":
    main()