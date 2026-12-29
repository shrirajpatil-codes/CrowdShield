
"""CrowdShield dashboard input and processing layer.

Connects Module 1 crowd detection and Module 2 heat analysis.
Does not calculate combined risk; that is handled by Module 3.
"""

from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import tempfile

import pandas as pd
import streamlit as st

import crowd_detection as cd
import heat_analysis as ha
import hashlib

@st.cache_resource
def load_crowd_model():
    return cd.load_model()

def heat_source_signature(mode, source_input, api_kwargs):
    """Identify the exact heat input currently selected."""

    if source_input is None:
        return None

    digest = hashlib.sha256()
    digest.update(str(mode).encode("utf-8"))
    digest.update(repr(api_kwargs).encode("utf-8"))

    if isinstance(source_input, (bytes, bytearray)):
        digest.update(source_input)

    elif isinstance(source_input, pd.DataFrame):
        digest.update(
            pd.util.hash_pandas_object(
                source_input, index=True
            ).values.tobytes()
        )
        digest.update(repr(list(source_input.columns)).encode("utf-8"))

    elif isinstance(source_input, (str, Path)):
        path = Path(source_input)
        digest.update(str(path.resolve()).encode("utf-8"))

        if path.exists():
            stat = path.stat()
            digest.update(str(stat.st_size).encode("utf-8"))
            digest.update(str(stat.st_mtime_ns).encode("utf-8"))

    else:
        digest.update(repr(source_input).encode("utf-8"))

    return digest.hexdigest()

def render_dashboard_inputs():
    """Render input controls and return native module results."""

    st.header("CrowdShield Data Inputs")

    # ---------------------------------------------------------
    # 1. ASSESSMENT TIMESTAMP
    # ---------------------------------------------------------
    st.subheader("Assessment Time")

    col1, col2, col3 = st.columns(3)

    assessment_date = col1.date_input(
        "Date of video's final processed frame",
        value=date.today(),
    )

    assessment_time = col2.time_input(
        "Time of video's final processed frame",
        value=datetime.now().time().replace(second=0, microsecond=0),
    )

    timezone_name = col3.text_input(
        "Timezone",
        value="Asia/Kolkata",
    ).strip()

    try:
        assessment_timezone = ZoneInfo(timezone_name)
        snapshot_dt = datetime.combine(
            assessment_date,
            assessment_time,
            tzinfo=assessment_timezone,
        )
        snapshot = snapshot_dt.isoformat()
    except (ZoneInfoNotFoundError, ValueError):
        st.error("Enter a valid timezone, such as Asia/Kolkata.")
        return None

    st.caption(
        "This timestamp is assigned to the final processed video frame. "
        "Enter the actual recording time, not the current processing time."
    )

    st.divider()

    # ---------------------------------------------------------
    # 2. MODULE 1 - CROWD DETECTION
    # ---------------------------------------------------------
    st.subheader("Module 1 — Crowd Detection")

    video_upload = st.file_uploader(
        "Upload crowd video",
        type=["mp4"],
        key="integration_video_upload",
        help="Upload an MP4 video up to 200 MB.",
    )

    crowd_result = st.session_state.get("integration_crowd_result")

    if video_upload is not None:

        if video_upload.size > 200 * 1024 * 1024:
            st.error("Video exceeds the 200 MB upload limit.")
            return None

        # Store a new upload without overwriting an existing result
        # until the user explicitly processes the new video.
        if (
            st.session_state.get("integration_video_id")
            != video_upload.file_id
        ):
            folder = Path(
                tempfile.mkdtemp(prefix="crowdshield_")
            )
            video_path = folder / "input.mp4"
            video_path.write_bytes(video_upload.getvalue())

            st.session_state["integration_video_id"] = video_upload.file_id
            st.session_state["integration_video_folder"] = str(folder)
            st.session_state["integration_crowd_result"] = None
            crowd_result = None

        folder = Path(
            st.session_state["integration_video_folder"]
        )
        video_path = folder / "input.mp4"

        try:
            video_info = cd.get_video_info(video_path)
        except Exception as exc:
            st.error(f"Could not read the uploaded video: {exc}")
            return None

        a, b, c = st.columns(3)
        a.metric("Duration", f"{video_info['duration']:.1f} s")
        b.metric("FPS", f"{video_info['fps']:.1f}")
        c.metric(
            "Resolution",
            f"{video_info['width']} × {video_info['height']}",
        )

        st.markdown("**Detection Settings**")

        a, b, c, d = st.columns(4)

        confidence = a.slider(
            "Confidence",
            0.10, 0.90, 0.35, 0.05,
            key="integration_confidence",
        )

        interval = b.slider(
            "Process every Nth frame",
            1, 30, 5,
            key="integration_interval",
        )

        max_seconds = c.slider(
            "Seconds to process",
            5, 120, 30, 5,
            key="integration_max_seconds",
        )

        imgsz = d.selectbox(
            "Detection size",
            [640, 960, 1280],
            key="integration_imgsz",
        )

        st.markdown("**Detection Zones**")

        defaults = pd.DataFrame(
            [
                ["Z1", "Left", 0.00, 0.30, 0.33, 1.00, 20.0],
                ["Z2", "Centre", 0.33, 0.30, 0.66, 1.00, 20.0],
                ["Z3", "Right", 0.66, 0.30, 1.00, 1.00, 20.0],
            ],
            columns=[
                "zone_id", "zone_name", "x1", "y1",
                "x2", "y2", "area_sqm",
            ],
        )

        zones = st.data_editor(
            defaults,
            hide_index=True,
            num_rows="fixed",
            key="integration_zones",
        ).to_dict("records")

        try:
            cd.validate_zones(zones)
        except (ValueError, TypeError) as exc:
            st.error(f"Check the detection zones: {exc}")
            return None

        st.image(
            cd.draw_zones(video_info["first_frame"].copy(), zones),
            caption="Detection zone preview",
        )

        if st.button(
            "Process Crowd Video",
            type="primary",
            key="integration_process_video",
        ):
            st.session_state["integration_crowd_result"] = None

            progress = st.progress(0.0)
            live_frame = st.empty()
            people_count = st.empty()

            def show_progress(value, frame, record):
                progress.progress(value)
                live_frame.image(frame)
                people_count.metric(
                    "People in current frame",
                    record["total_people"],
                )

            try:
                with st.spinner("Processing video..."):
                    result = cd.process_video(
                        video_path,
                        folder / "annotated.mp4",
                        load_crowd_model(),
                        zones,
                        confidence,
                        interval,
                        max_seconds,
                        imgsz,
                        on_frame=show_progress,
                    )

                st.session_state["integration_crowd_result"] = result
                st.success("Crowd video processing completed.")

            except Exception as exc:
                st.error(f"Crowd processing failed: {exc}")

        crowd_result = st.session_state.get(
            "integration_crowd_result"
        )

        if crowd_result:
            st.success("Crowd detection results are available.")

            a, b, c = st.columns(3)
            a.metric(
                "People in final frame",
                crowd_result["total_people"],
            )
            b.metric(
                "Peak people in one frame",
                crowd_result["summary"]["peak_people_in_one_frame"],
            )
            c.metric(
                "Frames processed",
                crowd_result["summary"]["frames_processed"],
            )

            annotated_path = Path(
                crowd_result["annotated_video_path"]
            )

            if annotated_path.exists():
                st.video(annotated_path.read_bytes())

    else:
        st.info("Upload an MP4 video to run crowd detection.")

    st.divider()

    # ---------------------------------------------------------
    # 3. MODULE 2 - HEAT ANALYSIS
    # ---------------------------------------------------------
    st.subheader("Module 2 — Heat Monitoring")

    heat_mode = st.radio(
        "Choose heat-data source",
        [
            "Upload CSV",
            "Use sample synthetic CSV",
            "Open-Meteo Historical API",
        ],
        horizontal=True,
        key="integration_heat_mode",
    )

    default_tz = st.text_input(
        "Fallback / display timezone (optional)",
        value="",
        key="integration_heat_timezone",
        help="Example: Asia/Kolkata. Leave blank to preserve source timezone.",
    ).strip() or None

    st.markdown("**Illustrative Heat Status Bands**")

    a, b = st.columns(2)

    amber_min = a.number_input(
        "Amber threshold (°C)",
        value=float(ha.DEFAULT_STATUS_CONFIG["amber_min_c"]),
        step=0.5,
        key="integration_amber_min",
    )

    red_min = b.number_input(
        "Red threshold (°C)",
        value=float(ha.DEFAULT_STATUS_CONFIG["red_min_c"]),
        step=0.5,
        key="integration_red_min",
    )

    if amber_min >= red_min:
        st.error("Amber threshold must be strictly below Red threshold.")
        return None

    status_config = {
        **ha.DEFAULT_STATUS_CONFIG,
        "amber_min_c": float(amber_min),
        "red_min_c": float(red_min),
    }

    source_input = None
    api_kwargs = {}

    # ---------------- CSV UPLOAD ----------------
    if heat_mode == "Upload CSV":

        heat_upload = st.file_uploader(
            "Upload hourly heat-data CSV",
            type=["csv"],
            key="integration_heat_upload",
            help=(
                "Required columns: timestamp, zone_id, "
                "temperature_c, relative_humidity_pct"
            ),
        )

        if heat_upload is not None:
            source_input = heat_upload.getvalue()

    # ---------------- SYNTHETIC SAMPLE ----------------
    elif heat_mode == "Use sample synthetic CSV":

        synthetic_source = "CrowdShield Synthetic Prototype Sample"

        synthetic_times = [
            snapshot_dt - timedelta(minutes=10),
            snapshot_dt - timedelta(minutes=5),
            snapshot_dt,
        ]

        synthetic_zones = [
    ("Z1", "Left", 25.2, 75),
    ("Z2", "Centre", 26.0, 72),
    ("Z3", "Right", 27.0, 70),
]

        synthetic_records = []

        for zone_id, zone_name, temperature, humidity in synthetic_zones:
            for reading_time in synthetic_times:
                synthetic_records.append({
                    "timestamp": reading_time.isoformat(),
                    "zone_id": zone_id,
                    "zone_name": zone_name,
                    "temperature_c": temperature,
                    "relative_humidity_pct": humidity,
                    "latitude": 16.7050,
                    "longitude": 74.2433,
                    "source": synthetic_source,
                    "data_type": "synthetic",
                })

        source_input = pd.DataFrame(synthetic_records)

        st.info(
            "Using generated synthetic demonstration data for "
            "Left, Centre and Right. Readings are aligned with "
            "the assessment timestamp. These are NOT real "
            "environmental measurements."
        )

    # ---------------- OPEN-METEO HISTORICAL API ----------------
    else:

        st.caption(
            "Historical regional weather reanalysis, not live "
            "venue sensor readings. Multiple mapped zones receive "
            "the same regional weather readings."
        )

        a, b, c, d = st.columns(4)

        latitude = a.number_input(
            "Latitude",
            value=16.7050,
            min_value=-90.0,
            max_value=90.0,
            format="%.4f",
            key="integration_latitude",
        )

        longitude = b.number_input(
            "Longitude",
            value=74.2433,
            min_value=-180.0,
            max_value=180.0,
            format="%.4f",
            key="integration_longitude",
        )

        default_end = date.today() - timedelta(days=7)
        default_start = default_end - timedelta(days=6)

        start_date = c.date_input(
            "Start date",
            value=default_start,
            key="integration_api_start",
        )

        end_date = d.date_input(
            "End date",
            value=default_end,
            key="integration_api_end",
        )

        a, b, c = st.columns(3)

        location_name = a.text_input(
            "Location label",
            value="Demo Location (Kolhapur region)",
            key="integration_api_location",
        )

        api_timezone = b.text_input(
            "API timezone",
            value="Asia/Kolkata",
            key="integration_api_timezone",
        )

        zones_text = c.text_input(
            "Zone mapping (id:name)",
            value=(
                "Z1:Main Entrance, "
                "Z2:Central Passage, "
                "Z3:Stage Front"
            ),
            key="integration_api_zones",
        )
        current_api_signature = (
            float(latitude),
            float(longitude),
            start_date.isoformat(),
            end_date.isoformat(),
            api_timezone.strip(),
            location_name.strip(),
            zones_text.strip(),
        )       

        if st.button(
            "Fetch Historical Weather Data",
            key="integration_fetch_weather",
        ):
            st.session_state["integration_api_payload"] = None
            st.session_state["integration_api_signature"] = None

            if start_date > end_date:
                st.error("Start date must be on or before end date.")
            else:
                zone_list = []

                for item in zones_text.split(","):
                    item = item.strip()

                    if not item:
                        continue

                    if ":" in item:
                        zid, zname = item.split(":", 1)
                        zone_list.append({
                            "zone_id": zid.strip(),
                            "zone_name": zname.strip(),
                        })
                    else:
                        zone_list.append({
                            "zone_id": item,
                            "zone_name": item,
                        })

                if not zone_list:
                    zone_list = [{
                        "zone_id": "Z1",
                        "zone_name": "Shared Regional Feed",
                    }]

                try:
                    with st.spinner(
                        "Fetching historical weather data..."
                    ):
                        df_api, meta_api = ha.fetch_open_meteo_historical(
                            latitude=latitude,
                            longitude=longitude,
                            start_date=start_date.isoformat(),
                            end_date=end_date.isoformat(),
                            timezone_name=api_timezone,
                            zone_ids=zone_list,
                            location_name=location_name,
                        )

                    st.session_state["integration_api_payload"] = (
                        df_api,
                        meta_api,
                    )
                    st.session_state["integration_api_signature"] = (
                        current_api_signature
                    )

                    st.success("Historical weather data fetched.")

                except Exception as exc:
                    st.error(
                        f"Could not fetch historical weather data: {exc}"
                    )
        api_payload = st.session_state.get(
            "integration_api_payload"
        )

        fetched_signature = st.session_state.get(
            "integration_api_signature"
        )

        if (
            api_payload is not None
            and fetched_signature == current_api_signature
        ):
            source_input, api_meta = api_payload

            api_kwargs = {
                "location": api_meta.get("location"),
                "default_source": api_meta.get("source"),
                "default_data_type": api_meta.get("data_type"),
            }
        else:
            st.info(
                "The selected API settings have changed, or data has "
                "not been fetched yet. Click Fetch Historical Weather "
                "Data to retrieve data for the current settings."
            )

    # Clear previously processed heat data whenever the input changes.
    current_heat_signature = heat_source_signature(
        heat_mode,
        source_input,
        api_kwargs,
    )

    previous_heat_signature = st.session_state.get(
        "integration_heat_signature"
    )

    if current_heat_signature != previous_heat_signature:
        st.session_state["integration_heat_result"] = None
        st.session_state["integration_heat_signature"] = (
            current_heat_signature
        )
    # ---------------------------------------------------------
    # 4. PROCESS HEAT DATA
    # ---------------------------------------------------------
    heat_result = None

    if source_input is not None:

        if st.button(
            "Process Heat Data",
            type="primary",
            key="integration_process_heat",
        ):
            try:
                with st.spinner("Processing heat data..."):
                    heat_result = ha.process_heat_data(
                        source_input,
                        status_config=status_config,
                        default_timezone=default_tz,
                        **api_kwargs,
                    )

                st.session_state["integration_heat_result"] = heat_result
                st.success("Heat-data processing completed.")

            except Exception as exc:
                st.session_state["integration_heat_result"] = None
                st.error(f"Heat-data processing failed: {exc}")

    else:
        st.info("Select or upload a heat-data source to continue.")

    heat_result = st.session_state.get("integration_heat_result")

    # ---------------------------------------------------------
    # 5. RETURN NATIVE RESULTS
    # ---------------------------------------------------------
    if crowd_result is None:
        st.warning("Crowd detection results are not available yet.")

    if heat_result is None:
        st.warning("Processed heat-data results are not available yet.")

    if crowd_result is None or heat_result is None:
        return None

    return {
        "crowd_result": crowd_result,
        "heat_result": heat_result,
        "snapshot": snapshot,
    }
