"""CrowdShield Module 1: crowd detection and density estimation (prototype).

process_video(video_path, output_path, model, zones, confidence=0.35,
              frame_interval=5, max_seconds=30, imgsz=640, on_frame=None) -> dict
zones: list of {zone_id, zone_name, x1, y1, x2, y2, area_sqm}
       x/y are fractions of the frame (0 to 1), measured from the top-left.
on_frame(progress_0_to_1, annotated_rgb_frame, frame_record) is optional.

Returns:
  total_people, zone_results : latest processed frame
  density      : people inside zones / total zone area
  risk_level   : worst zone level
  timestamp    : seconds into the video
  annotated_video_path
  density_history : list of {timestamp, zone_id, people_count, density, risk_level}
  video_info, summary
"""
from datetime import datetime, timedelta

import cv2
import imageio_ffmpeg
import numpy as np

COLORS = {"Green": (60, 160, 40), "Amber": (0, 165, 255), "Red": (40, 40, 220)}  # BGR
RANK = {"Green": 1, "Amber": 2, "Red": 3}


def load_model(weights="yolo11n.pt"):
    try:
        from ultralytics import YOLO
        return YOLO(weights)  # downloads on first use
    except Exception as exc:
        raise RuntimeError(f"Could not load YOLO model: {exc}") from exc


def classify_density(density):
    """Prototype thresholds, not validated safety limits."""
    if density >= 5:
        return "Red"
    return "Amber" if density >= 4 else "Green"


def validate_zones(zones):
    if not zones:
        raise ValueError("At least one zone is required.")
    for z in zones:
        if not (0 <= z["x1"] < z["x2"] <= 1 and 0 <= z["y1"] < z["y2"] <= 1):
            raise ValueError(f"{z['zone_id']}: need 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1.")
        if not z["area_sqm"] > 0:
            raise ValueError(f"{z['zone_id']}: area must be above 0.")
    if len({z["zone_id"] for z in zones}) != len(zones):
        raise ValueError("Zone IDs must be unique.")


def calculate_zone_density(boxes, frame_width, frame_height, zones):
    """boxes: (x1, y1, x2, y2) in pixels. Each foot-point counts in one zone at most."""
    counts = [0] * len(zones)
    for x1, _, x2, y2 in boxes:
        fx = min((x1 + x2) / 2 / frame_width, 0.999999)
        fy = min(y2 / frame_height, 0.999999)
        for i, z in enumerate(zones):
            if z["x1"] <= fx < z["x2"] and z["y1"] <= fy < z["y2"]:
                counts[i] += 1
                break  # overlapping zones: the first one wins
    results = []
    for z, count in zip(zones, counts):
        density = round(count / z["area_sqm"], 2)
        results.append({"zone_id": z["zone_id"], "zone_name": z["zone_name"],
                        "area_sqm": z["area_sqm"], "people_count": count,
                        "density": density, "risk_level": classify_density(density)})
    return results


def draw_zones(frame, zones, results=None):
    h, w = frame.shape[:2]
    for i, z in enumerate(zones):
        color = COLORS[results[i]["risk_level"]] if results else (255, 160, 0)
        p1 = (int(z["x1"] * w), int(z["y1"] * h))
        p2 = (int(z["x2"] * w) - 1, int(z["y2"] * h) - 1)
        label = z["zone_id"]
        if results:
            label += f": {results[i]['people_count']} | {results[i]['density']:.2f}/m2"
        cv2.rectangle(frame, p1, p2, color, 2)
        cv2.putText(frame, label, (p1[0] + 5, p1[1] + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
    return frame


def get_video_info(path):
    """Validate a video and return its details plus the first frame (RGB)."""
    cap = cv2.VideoCapture(str(path))
    ok, frame = cap.read()
    fps = cap.get(cv2.CAP_PROP_FPS)
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    if not ok:
        raise ValueError("Cannot read this video. It may be corrupt or use an unsupported codec.")
    fps = fps if 0 < fps <= 240 else 25.0
    return {"fps": fps, "width": frame.shape[1], "height": frame.shape[0],
            "duration": max(total, 0) / fps,
            "first_frame": cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)}

def detect_people(model, frame, confidence, imgsz):
    """Run YOLO on overlapping tiles, then remove duplicate boxes."""
    h, w = frame.shape[:2]
    tile = max(min(w, h) // 2, 640)

    def starts(length):
        last = max(length - tile, 0)
        return sorted(set(range(0, last, int(tile * 0.75))) | {last})

    boxes, scores = [], []
    for top in starts(h):
        for left in starts(w):
            crop = frame[top:top + tile, left:left + tile]
            ch, cw = crop.shape[:2]
            det = model.predict(crop, classes=[0], conf=confidence, imgsz=imgsz,
                                max_det=1000, device="cpu", verbose=False)[0].boxes
            for (x1, y1, x2, y2), s in zip(det.xyxy.cpu().numpy(), det.conf.cpu().numpy()):
                # skip people cut by an inner tile edge; a neighbouring tile sees them
                if ((left > 0 and x1 <= 2) or (top > 0 and y1 <= 2)
                        or (left + cw < w and x2 >= cw - 2)
                        or (top + ch < h and y2 >= ch - 2)):
                    continue
                boxes.append([x1 + left, y1 + top, x2 + left, y2 + top])
                scores.append(float(s))

    if not boxes:
        return np.empty((0, 4)), []
    xywh = [[float(a), float(b), float(c - a), float(d - b)] for a, b, c, d in boxes]
    keep = np.array(cv2.dnn.NMSBoxes(xywh, scores, confidence, 0.5)).flatten()
    return np.array(boxes)[keep], [scores[i] for i in keep]

def process_video(video_path, output_path, model, zones, confidence=0.35,
                  frame_interval=5, max_seconds=30, imgsz=640, on_frame=None):
    validate_zones(zones)
    info = get_video_info(video_path)
    info.pop("first_frame")
    fps, step = info["fps"], max(int(frame_interval), 1)
    limit = int(max_seconds * fps)
    if info["duration"]:
        limit = min(limit, int(round(info["duration"] * fps)))

    scale = min(1.0, 960 / info["width"])
    size = (max(int(info["width"] * scale) // 2 * 2, 2),
            max(int(info["height"] * scale) // 2 * 2, 2))
    writer = imageio_ffmpeg.write_frames(
        str(output_path), size, fps=fps / step, pix_fmt_in="bgr24", codec="libx264",
        quality=None, macro_block_size=2, output_params=["-crf", "28"])
    writer.send(None)

    cap = cv2.VideoCapture(str(video_path))
    history, totals, results = [], [], None
    try:
        for index in range(limit):
            if not cap.grab():
                break
            if index % step:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                break
            boxes, scores = detect_people(model, frame, confidence, imgsz)            
            results = calculate_zone_density(boxes, frame.shape[1], frame.shape[0], zones)

            out = cv2.resize(frame, size)
            sx, sy = size[0] / frame.shape[1], size[1] / frame.shape[0]
            for (x1, y1, x2, y2), conf in zip(boxes, scores):
                p1, p2 = (int(x1 * sx), int(y1 * sy)), (int(x2 * sx), int(y2 * sy))
                cv2.rectangle(out, p1, p2, (255, 220, 0), 1)
                cv2.putText(out, f"{conf:.2f}", (p1[0], max(p1[1] - 3, 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 220, 0), 1)
                cv2.circle(out, ((p1[0] + p2[0]) // 2, p2[1]), 3, (255, 0, 255), -1)
            draw_zones(out, zones, results)
            cv2.putText(out, f"People: {len(boxes)} (estimate)", (10, size[1] - 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            writer.send(np.ascontiguousarray(out))

            stamp = round(index / fps, 2)
            totals.append({"timestamp": stamp, "total_people": len(boxes)})
            history += [{"timestamp": stamp, **{k: r[k] for k in
                         ("zone_id", "people_count", "density", "risk_level")}}
                        for r in results]
            if on_frame:
                on_frame(min((index + 1) / limit, 1.0),
                         cv2.cvtColor(out, cv2.COLOR_BGR2RGB), totals[-1])
    finally:
        cap.release()
        writer.close()

    if not totals:
        raise ValueError("No frames were processed.")
    area = sum(z["area_sqm"] for z in zones)
    return {
        "total_people": totals[-1]["total_people"],
        "zone_results": results,
        "density": round(sum(r["people_count"] for r in results) / area, 2),
        "risk_level": max((r["risk_level"] for r in results), key=RANK.get),
        "timestamp": totals[-1]["timestamp"],
        "annotated_video_path": str(output_path),
        "density_history": history,
        "video_info": info,
        "summary": {"frames_processed": len(totals),
                    "peak_people_in_one_frame": max(t["total_people"] for t in totals),
                    "peak_zone_density": max(h["density"] for h in history)},
    }


def to_dashboard_data(result, start=None):
    """Convert a result to the dashboard's crowd fields ('zones' and 'history')."""
    start = start or datetime.now()
    keys = ("zone_id", "zone_name", "people_count", "area_sqm")
    return {
        "zones": [{k: r[k] for k in keys} for r in result["zone_results"]],
        "history": [{"zone_id": h["zone_id"], "density": h["density"],
                     "timestamp": (start + timedelta(seconds=h["timestamp"])).isoformat()}
                    for h in result["density_history"]],
    }