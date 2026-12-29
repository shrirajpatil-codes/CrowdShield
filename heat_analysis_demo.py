"""CrowdShield - Module 2: Standalone Streamlit Demo for Heat Monitoring.

Run with:
    streamlit run heat_analysis_demo.py

Uses reusable logic from `heat_analysis.py`. Does NOT modify Module 1 or
Module 4 files, and does NOT calculate combined crowd-and-heat risk.
"""
from __future__ import annotations

from datetime import date, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import heat_analysis as ha

COLORS = {
    "Green": "#15803d",
    "Amber": "#b45309",
    "Red": "#b91c1c",
    "Unavailable": "#64748b",
}
NAVY = "#102a43"

CSS = """<style>
.stApp {background:#f4f6f8; color:#102a43}
.block-container {max-width:1280px; padding-top:2.8rem}
h1,h2,h3,label {color:#102a43 !important}
.top {background:#102a43; color:white; padding:18px 24px; border-radius:8px;
 display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px}
.top b {font-size:26px}
.pill {background:#fde68a; color:#422006; padding:6px 12px; border-radius:4px; font-weight:700; font-size:13px}
.cards {display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin:10px 0}
.card {background:white; border:1px solid #d9e2ec; border-top:4px solid; border-radius:6px; padding:14px 16px}
.card strong {display:block; font-size:28px; margin-top:4px}
.card small {color:#486581; font-size:12px}
.badge {color:white; padding:3px 10px; border-radius:4px; font-weight:600; font-size:13px}
.scroll {overflow-x:auto; margin-bottom:8px}
table.cs {width:100%; border-collapse:collapse; background:white; color:#102a43; font-size:14px}
table.cs th, table.cs td {border:1px solid #d9e2ec; padding:8px 11px; text-align:left}
table.cs th {background:#eaf0f6}
</style>"""


def html(content: str) -> None:
    st.markdown(content, unsafe_allow_html=True)


def badge(level: str) -> str:
    safe_level = level if level in COLORS else "Unavailable"
    return f'<span class="badge" style="background:{COLORS[safe_level]}">{escape(safe_level)}</span>'


def fmt(value, pattern: str, fallback: str = "Not available") -> str:
    if value is None or pd.isna(value):
        return fallback
    return pattern.format(value)


def render_table(headers: list[str], rows: list[list[str]]) -> None:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    html(f'<div class="scroll"><table class="cs"><tr>{head}</tr>{body}</table></div>')


def style_chart(fig: go.Figure, y_title: str, x_title: str = "Timestamp") -> None:
    fig.update_layout(
        template="plotly_white",
        height=340,
        xaxis_title=x_title,
        yaxis_title=y_title,
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=NAVY),
        margin=dict(l=12, r=12, t=20, b=12),
        legend=dict(orientation="h", y=-0.25),
    )
    st.plotly_chart(fig, width="stretch", theme=None)


def main() -> None:
    st.set_page_config(
        page_title="CrowdShield · Module 2 Heat Monitoring",
        page_icon="🌡️",
        layout="wide",
    )
    html(CSS)

    html(
        '<div class="top">'
        '<div><b>🛡️ CrowdShield · Module 2</b><br>Heat Monitoring &amp; Environmental Risk Analysis</div>'
        '<div><span class="pill">SOFTWARE-ONLY PROTOTYPE · NOT LIVE VENUE SENSORS</span></div>'
        '</div>'
    )
    st.caption(
        "Analyses environmental heat conditions only (temperature, relative humidity, and optional "
        "source-supplied metrics). Combined crowd-and-heat risk belongs to Module 3."
    )

    # ---------------- SIDEBAR: DATA SOURCE & ILLUSTRATIVE BANDS ----------------
    with st.sidebar:
        st.header("Data Input")
        mode = st.radio(
            "Choose input source",
            ["Upload CSV", "Use sample synthetic CSV", "Open-Meteo Historical API"],
        )

        default_tz = st.text_input(
            "Fallback / display timezone (optional)",
            value="",
            help="Leave blank to preserve source timezone offset. Example: Asia/Kolkata or UTC.",
        ).strip() or None

        st.divider()
        st.header("Illustrative Status Bands")
        st.caption(
            "Prototype display bands for Heat Index estimate (°C). "
            "NOT official medical, occupational, or public-safety limits."
        )
        amber_min = st.number_input(
            "Amber threshold (°C)",
            value=float(ha.DEFAULT_STATUS_CONFIG["amber_min_c"]),
            step=0.5,
        )
        red_min = st.number_input(
            "Red threshold (°C)",
            value=float(ha.DEFAULT_STATUS_CONFIG["red_min_c"]),
            step=0.5,
        )
        if amber_min >= red_min:
            st.error("Amber threshold must be strictly less than Red threshold.")
            st.stop()
        status_config = {
            **ha.DEFAULT_STATUS_CONFIG,
            "amber_min_c": float(amber_min),
            "red_min_c": float(red_min),
        }

    # ---------------- LOAD INPUT ----------------
    raw_df = None
    source_input = None
    api_kwargs: dict = {}

    if mode == "Upload CSV":
        upload = st.file_uploader(
            "Upload hourly weather CSV",
            type=["csv"],
            help="Required columns: timestamp, zone_id, temperature_c, relative_humidity_pct",
        )
        if not upload:
            st.info(
                "Upload a CSV file to begin, or switch to **Use sample synthetic CSV** or "
                "**Open-Meteo Historical API** in the sidebar."
            )
            st.stop()
        source_input = upload.getvalue()
    elif mode == "Use sample synthetic CSV":
        sample_path = Path(__file__).parent / "sample_heat_data.csv"
        if not sample_path.exists():
            st.error(f"Sample CSV not found at {sample_path}.")
            st.stop()
        st.info(
            "Loaded `sample_heat_data.csv` — clearly labelled **synthetic** prototype data "
            "(24 hourly records mapped as a shared regional feed). Not real venue observations."
        )
        source_input = sample_path
    else:
        st.subheader("Open-Meteo Historical Weather API (ERA5 Reanalysis)")
        st.caption(
            "Regional historical grid reanalysis data — NOT live venue sensor readings. "
            "If mapped to multiple zones, all zones receive identical regional readings."
        )
        c1, c2, c3, c4 = st.columns(4)
        lat = c1.number_input("Latitude", value=16.7050, min_value=-90.0, max_value=90.0, format="%.4f")
        lon = c2.number_input("Longitude", value=74.2433, min_value=-180.0, max_value=180.0, format="%.4f")
        default_end = date.today() - timedelta(days=7)
        default_start = default_end - timedelta(days=6)
        start_d = c3.date_input("Start date", value=default_start)
        end_d = c4.date_input("End date", value=default_end)

        c5, c6, c7 = st.columns(3)
        loc_name = c5.text_input("Location label", value="Demo Location (Kolhapur region)")
        api_tz = c6.text_input("API timezone", value="Asia/Kolkata")
        zones_text = c7.text_input(
            "Map to zones (id:name, comma-separated)",
            value="Z1:Main Entrance, Z2:Central Passage, Z3:Stage Front",
        )
        if st.button("Fetch historical weather data", type="primary"):
            if start_d > end_d:
                st.error("Start date must be on or before end date.")
                st.stop()
            zone_list = []
            for item in zones_text.split(","):
                item = item.strip()
                if not item:
                    continue
                if ":" in item:
                    zid, zname = item.split(":", 1)
                    zone_list.append({"zone_id": zid.strip(), "zone_name": zname.strip()})
                else:
                    zone_list.append({"zone_id": item, "zone_name": item})
            if not zone_list:
                zone_list = [{"zone_id": "Z1", "zone_name": "Shared Regional Feed"}]
            try:
                with st.spinner("Requesting Open-Meteo Archive API..."):
                    df_api, meta_api = ha.fetch_open_meteo_historical(
                        latitude=lat,
                        longitude=lon,
                        start_date=start_d.isoformat(),
                        end_date=end_d.isoformat(),
                        timezone_name=api_tz,
                        zone_ids=zone_list,
                        location_name=loc_name,
                    )
                st.session_state["api_payload"] = (df_api, meta_api)
            except Exception as exc:
                st.error(f"Could not fetch Open-Meteo data: {exc}")
                st.stop()

        if "api_payload" not in st.session_state:
            st.info("Configure coordinates and date range, then click **Fetch historical weather data**.")
            st.stop()
        source_input, api_meta = st.session_state["api_payload"]
        api_kwargs = {
            "location": api_meta.get("location"),
            "default_source": api_meta.get("source"),
            "default_data_type": api_meta.get("data_type"),
        }

    # ---------------- LOAD, VALIDATE & PROCESS ----------------
    try:
        raw_df, _ = ha.load_heat_data(source_input)
        result = ha.process_heat_data(
            source_input,
            status_config=status_config,
            default_timezone=default_tz,
            **api_kwargs,
        )
    except Exception as exc:
        st.error(f"Failed to load or process input data: {exc}")
        st.stop()

    quality = result["data_quality"]
    zone_results = result["zone_results"]
    history_df = pd.DataFrame(result["history"])

    # ---------------- PROVENANCE & QUALITY SUMMARY ----------------
    st.subheader("Source & Data Quality Summary")
    dtype_text = str(result.get("data_type") or "unspecified")
    src_text = str(result.get("source") or "Unspecified")
    loc = result.get("location") or {}
    loc_text = loc.get("name") or "Not specified"
    if loc.get("latitude") is not None and loc.get("longitude") is not None:
        loc_text += f" ({loc['latitude']}, {loc['longitude']})"
    tr = quality.get("time_range") or {}
    range_text = (
        f"{tr['start']} → {tr['end']}"
        if tr.get("start") and tr.get("end")
        else "Unavailable"
    )

    q_cards = [
        ("Data type", escape(dtype_text), NAVY, "Never labelled live venue sensor"),
        ("Rows (raw / cleaned)", f"{quality.get('row_count', 0)} / {quality.get('cleaned_row_count', 0)}", NAVY, "Original input kept unchanged"),
        ("Missing rows", str(quality.get("missing_rows", 0)), COLORS["Amber"] if quality.get("missing_rows", 0) else COLORS["Green"], "Not silently filled"),
        ("Duplicates (zone+time)", str(quality.get("duplicate_zone_timestamps", 0)), COLORS["Amber"] if quality.get("duplicate_zone_timestamps", 0) else COLORS["Green"], f"Dropped in clean copy: {quality.get('duplicates_dropped', 0)}"),
        ("RH out of 0–100%", str(quality.get("humidity_out_of_range", 0)), COLORS["Red"] if quality.get("humidity_out_of_range", 0) else COLORS["Green"], "Flagged; excluded from Heat Index"),
    ]
    html(
        '<div class="cards">'
        + "".join(
            f'<div class="card" style="border-top-color:{c}">{label}'
            f'<strong style="font-size:20px">{val}</strong><small>{note}</small></div>'
            for label, val, c, note in q_cards
        )
        + "</div>"
    )
    st.markdown(
        f"**Source:** {escape(src_text)} &nbsp;|&nbsp; "
        f"**Location:** {escape(loc_text)} &nbsp;|&nbsp; "
        f"**Timezone status:** `{escape(str(quality.get('timezone_status', 'unknown')))}` &nbsp;|&nbsp; "
        f"**Time range:** `{escape(range_text)}`"
    )

    if quality.get("errors"):
        for err in quality["errors"]:
            st.error(f"Validation error: {err}")
    if quality.get("warnings"):
        with st.expander(f"Validation warnings & notes ({len(quality['warnings'])})", expanded=bool(quality.get("errors"))):
            for w in quality["warnings"]:
                st.warning(w)
            for n in quality.get("cleaning_notes", []):
                st.info(f"Cleaning note: {n}")

    missing_by_col = quality.get("missing_values") or {}
    if missing_by_col:
        with st.expander("Missing values by column"):
            miss_rows = [[escape(str(col)), str(cnt)] for col, cnt in missing_by_col.items()]
            render_table(["Column", "Missing count"], miss_rows)

    with st.expander("Preview raw input data (unchanged)"):
        st.dataframe(raw_df.head(50), width="stretch", hide_index=True)

    if not zone_results or history_df.empty:
        st.warning("No valid zone summaries can be produced until validation errors above are resolved.")
        st.stop()

    # ---------------- ZONE FILTER ----------------
    zone_names = {z["zone_id"]: z["zone_name"] for z in zone_results}
    selected_zones = st.multiselect(
        "Filter zones",
        options=list(zone_names.keys()),
        default=list(zone_names.keys()),
        format_func=lambda zid: f"{zid} — {zone_names[zid]}",
    )
    if not selected_zones:
        st.info("Select at least one zone to display metrics and charts.")
        st.stop()

    filtered_zones = [z for z in zone_results if z["zone_id"] in selected_zones]
    filtered_history = history_df[history_df["zone_id"].isin(selected_zones)].copy()
    filtered_history["timestamp_dt"] = pd.to_datetime(
        filtered_history["timestamp"], errors="coerce", utc=True
    )

    # ---------------- LATEST METRIC CARDS ----------------
    st.subheader("Latest Environmental Metrics")
    temps = [z["temperature_c"] for z in filtered_zones if z["temperature_c"] is not None]
    rhs = [z["relative_humidity_pct"] for z in filtered_zones if z["relative_humidity_pct"] is not None]
    his = [z["heat_index_c"] for z in filtered_zones if z["heat_index_c"] is not None]
    wbgts = [z["wbgt_c"] for z in filtered_zones if z["wbgt_c"] is not None]

    metric_cards = [
        ("Latest temp (max zone)", f"{max(temps):.1f} °C" if temps else "Unavailable", NAVY, "Near-surface air temperature"),
        ("Latest RH (mean zone)", f"{sum(rhs)/len(rhs):.1f} %" if rhs else "Unavailable", NAVY, "Relative humidity (0–100%)"),
        ("Heat Index estimate", f"{max(his):.1f} °C" if his else "Not applicable", COLORS["Amber"] if his else COLORS["Unavailable"], "NOAA/NWS estimate — NOT WBGT"),
        ("WBGT (source-supplied)", f"{max(wbgts):.2f} °C" if wbgts else "Not available", COLORS["Unavailable"], "Never derived from T & RH alone"),
    ]
    html(
        '<div class="cards">'
        + "".join(
            f'<div class="card" style="border-top-color:{c}">{label}'
            f'<strong>{val}</strong><small>{note}</small></div>'
            for label, val, c, note in metric_cards
        )
        + "</div>"
    )

    # ---------------- TIME-SERIES CHARTS ----------------
    st.subheader("Environmental Trends")
    palette = ["#1d4ed8", "#0f766e", "#7c3aed", "#be185d", "#b45309"]

    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("**Temperature (°C) over time**")
        fig_t = go.Figure()
        for i, zid in enumerate(selected_zones):
            g = filtered_history[filtered_history["zone_id"] == zid].sort_values("timestamp_dt")
            fig_t.add_scatter(
                x=g["timestamp"],
                y=g["temperature_c"],
                name=f"{zid} ({zone_names[zid]})",
                mode="lines+markers",
                line=dict(color=palette[i % len(palette)]),
            )
        style_chart(fig_t, "Temperature (°C)")

    with c_right:
        st.markdown("**Relative Humidity (%) over time**")
        fig_rh = go.Figure()
        for i, zid in enumerate(selected_zones):
            g = filtered_history[filtered_history["zone_id"] == zid].sort_values("timestamp_dt")
            fig_rh.add_scatter(
                x=g["timestamp"],
                y=g["relative_humidity_pct"],
                name=f"{zid} ({zone_names[zid]})",
                mode="lines+markers",
                line=dict(color=palette[i % len(palette)]),
            )
        fig_rh.update_yaxes(range=[0, 105])
        style_chart(fig_rh, "Relative Humidity (%)")

    st.markdown("**Heat Index estimate (°C) over time** (plotted only where NOAA/NWS method applies)")
    hi_valid_df = filtered_history.dropna(subset=["heat_index_c"])
    if hi_valid_df.empty:
        st.info(
            "Heat Index estimate is not applicable for any records in the selected zone(s) "
            "(inputs are outside the NOAA/NWS Rothfusz valid range or missing)."
        )
    else:
        fig_hi = go.Figure()
        for i, zid in enumerate(selected_zones):
            g = filtered_history[filtered_history["zone_id"] == zid].sort_values("timestamp_dt")
            if g["heat_index_c"].notna().any():
                fig_hi.add_scatter(
                    x=g["timestamp"],
                    y=g["heat_index_c"],
                    name=f"{zid} ({zone_names[zid]})",
                    mode="lines+markers",
                    connectgaps=False,
                    line=dict(color=palette[i % len(palette)]),
                )
        fig_hi.add_hline(
            y=status_config["amber_min_c"],
            line_dash="dot",
            line_color=COLORS["Amber"],
            annotation_text=f"Illustrative Amber ({status_config['amber_min_c']:.1f} °C)",
        )
        fig_hi.add_hline(
            y=status_config["red_min_c"],
            line_dash="dot",
            line_color=COLORS["Red"],
            annotation_text=f"Illustrative Red ({status_config['red_min_c']:.1f} °C)",
        )
        style_chart(fig_hi, "Heat Index estimate (°C)")

    # ---------------- ZONE SUMMARY TABLE ----------------
    st.subheader("Zone-wise Latest Summary")
    if any(z.get("shared_regional_feed") for z in filtered_zones):
        st.info(
            "Shared regional weather feed detected: zones show identical grid/regional readings "
            "with no invented zone-specific variations."
        )

    has_wind = any(z.get("wind_speed_ms") is not None for z in filtered_zones)
    has_apparent = any(z.get("apparent_temperature_c") is not None for z in filtered_zones)
    has_solar = any(z.get("solar_radiation") is not None for z in filtered_zones)

    headers = [
        "Zone ID",
        "Zone Name",
        "Latest Timestamp",
        "Temp (°C)",
        "RH (%)",
    ]
    if has_wind:
        headers.append("Wind (m/s)")
    if has_apparent:
        headers.append("Apparent Temp (°C)")
    if has_solar:
        headers.append("Solar Rad.")
    headers.extend([
        "Heat Index est. (°C)",
        "WBGT (°C)",
        "Illustrative Status",
        "Method",
    ])

    rows = []
    for z in filtered_zones:
        wbgt_str = fmt(z.get("wbgt_c"), "{:.2f} °C", "Not available")
        row = [
            escape(z["zone_id"]),
            escape(z["zone_name"]),
            escape(str(z.get("timestamp") or "—")),
            fmt(z.get("temperature_c"), "{:.1f}", "—"),
            fmt(z.get("relative_humidity_pct"), "{:.1f}", "—"),
        ]
        if has_wind:
            row.append(fmt(z.get("wind_speed_ms"), "{:.2f}", "—"))
        if has_apparent:
            row.append(fmt(z.get("apparent_temperature_c"), "{:.1f}", "—"))
        if has_solar:
            row.append(fmt(z.get("solar_radiation"), "{:.1f}", "—"))
        row.extend([
            fmt(z.get("heat_index_c"), "{:.1f}", "Not applicable"),
            escape(wbgt_str),
            badge(z.get("heat_status", "Unavailable")),
            escape(z.get("method", "")),
        ])
        rows.append(row)
    render_table(headers, rows)
    st.caption(
        f"Illustrative prototype bands on Heat Index estimate: "
        f"Green < {status_config['amber_min_c']:.1f} °C, "
        f"Amber {status_config['amber_min_c']:.1f} to < {status_config['red_min_c']:.1f} °C, "
        f"Red ≥ {status_config['red_min_c']:.1f} °C. "
        "These are NOT official medical, occupational, or public-safety limits."
    )

    # ---------------- EXPORTS & LIMITATIONS ----------------
    st.subheader("Export Results (for Module 3 Integration)")
    clean_csv = ha.clean_df_to_csv(history_df)
    summary_csv = ha.zone_summary_to_csv(result)
    result_json = ha.result_to_json(result)

    d1, d2, d3 = st.columns(3)
    d1.download_button(
        "Download cleaned time-series CSV",
        data=clean_csv,
        file_name="heat_cleaned_timeseries.csv",
        mime="text/csv",
    )
    d2.download_button(
        "Download zone summary CSV",
        data=summary_csv,
        file_name="heat_zone_summary.csv",
        mime="text/csv",
    )
    d3.download_button(
        "Download Module 3 result JSON",
        data=result_json,
        file_name="heat_module2_result.json",
        mime="application/json",
    )

    with st.expander("Module 2 output JSON preview & dashboard bridge (`to_dashboard_data`)"):
        st.json(ha.to_dashboard_data(result))

    with st.expander("Known limitations & cautions"):
        for lim in result.get("limitations", ha.STANDARD_LIMITATIONS):
            st.write(f"- {lim}")


if __name__ == "__main__":
    main()
