"""Standalone Streamlit test page for Module 1."""
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

import crowd_detection as cd

st.set_page_config(page_title="CrowdShield Detection", layout="wide")
st.title("CrowdShield: Crowd Detection")
st.caption("Prototype estimates. Density depends on the zone areas you enter and is not calibrated.")

cached_model = st.cache_resource(cd.load_model)

upload = st.file_uploader("Upload a crowd video (MP4, up to 200 MB)", type=["mp4"])
if not upload:
    st.stop()
if upload.size > 200 * 1024 * 1024:
    st.error("File is larger than 200 MB.")
    st.stop()

if st.session_state.get("file_id") != upload.file_id:
    folder = Path(tempfile.mkdtemp(prefix="crowdshield_"))
    (folder / "input.mp4").write_bytes(upload.getvalue())
    st.session_state.update(file_id=upload.file_id, folder=folder, result=None)
folder = st.session_state.folder

try:
    info = cd.get_video_info(folder / "input.mp4")
except ValueError as exc:
    st.error(str(exc))
    st.stop()

a, b, c = st.columns(3)
a.metric("Duration", f"{info['duration']:.1f} s")
b.metric("FPS", f"{info['fps']:.1f}")
c.metric("Resolution", f"{info['width']} × {info['height']}")

st.subheader("Detection settings")
a, b, c, d = st.columns(4)
confidence = a.slider("Confidence", 0.10, 0.90, 0.35, 0.05)
interval = b.slider("Process every Nth frame", 1, 30, 5)
max_seconds = c.slider("Seconds to process", 5, 120, 30, 5)
imgsz = d.selectbox("Detection size", [640, 960, 1280],
                    help="Larger finds smaller people but is slower.")

st.subheader("Zones")
st.caption("x and y are fractions of the frame from the top-left. Replace the sample areas.")
defaults = pd.DataFrame(
    [["Z1", "Left", 0.00, 0.30, 0.33, 1.00, 20.0],
     ["Z2", "Centre", 0.33, 0.30, 0.66, 1.00, 20.0],
     ["Z3", "Right", 0.66, 0.30, 1.00, 1.00, 20.0]],
    columns=["zone_id", "zone_name", "x1", "y1", "x2", "y2", "area_sqm"])
zones = st.data_editor(defaults, hide_index=True, num_rows="fixed").to_dict("records")

try:
    cd.validate_zones(zones)
except (ValueError, TypeError) as exc:
    st.error(f"Check the zone table: {exc}")
    st.stop()
st.image(cd.draw_zones(info["first_frame"].copy(), zones), caption="Zone preview")

if st.button("Process video", type="primary"):
    st.session_state.result = None
    bar, live, count = st.progress(0.0), st.empty(), st.empty()

    def show(progress, frame, record):
        bar.progress(progress)
        live.image(frame)
        count.metric("People in current frame", record["total_people"])

    try:
        st.session_state.result = cd.process_video(
            folder / "input.mp4", folder / "annotated.mp4", cached_model(), zones,
            confidence, interval, max_seconds, imgsz, on_frame=show)
        live.empty()
        count.empty()
    except Exception as exc:
        st.error(f"Processing failed: {exc}")

result = st.session_state.result
if result:
    st.subheader("Results")
    st.caption("From the last processing run. Process again after changing settings.")
    a, b, c, d = st.columns(4)
    a.metric("People (last frame)", result["total_people"])
    b.metric("Peak people in a frame", result["summary"]["peak_people_in_one_frame"])
    c.metric("Zone density (people/m²)", result["density"])
    icons = {"Green": "🟢", "Amber": "🟠", "Red": "🔴"}
    d.metric("Highest zone risk", f"{icons[result['risk_level']]} {result['risk_level']}")

    table = pd.DataFrame(result["zone_results"])
    table["risk_level"] = table["risk_level"].map(lambda r: f"{icons[r]} {r}")
    st.dataframe(table, hide_index=True)
    st.caption("Green < 4, Amber 4 to < 5, Red ≥ 5 people/m² (prototype thresholds).")

    history = pd.DataFrame(result["density_history"])
    st.line_chart(history.pivot(index="timestamp", columns="zone_id", values="density"),
                  x_label="Video time (s)", y_label="Estimated people/m²")
    st.write(f"Processed {result['summary']['frames_processed']} frames. "
             f"Peak zone density: {result['summary']['peak_zone_density']} people/m².")

    video = Path(result["annotated_video_path"]).read_bytes()
    st.video(video)
    st.download_button("Download annotated video", video,
                       "crowdshield_annotated.mp4", "video/mp4")