import os
import cv2
import requests
from datetime import datetime
from processors.vehicle_detect import VehicleDetector
from processors.anpr_detect import ANPRDetector
from processors.ocr_method import SimpleOCRProcessor
from processors.centroid_tracker import CentroidTracker
from config import (
    VEHICLE_CONFIDENCE,
    PLATE_CONFIDENCE,
    VEHICLE_MODEL_PATH,
    PLATE_MODEL_PATH,
    VEHICLE_DIR,
    PLATE_DIR,
    API_DETECTION_ENDPOINT,
)

# ===========================================================
# Initialization
# ===========================================================
os.makedirs(VEHICLE_DIR, exist_ok=True)
os.makedirs(PLATE_DIR, exist_ok=True)
os.makedirs("debug", exist_ok=True)

vehicle_detector = VehicleDetector(VEHICLE_MODEL_PATH)
plate_detector = ANPRDetector(PLATE_MODEL_PATH)
ocr_engine = SimpleOCRProcessor()
tracker = CentroidTracker(max_disappeared=30)

print("[INFO] Models initialized successfully.")
print(f"[INFO] Saving results to: {VEHICLE_DIR} and {PLATE_DIR}")

# ===========================================================
# Helpers
# ===========================================================
def preprocess_plate(img):
    """Prepare number-plate for OCR."""
    if img is None or img.size == 0:
        return img
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 5, 75, 75)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def safe_expand(bbox, image_shape, scale=0.5):
    """Expand a bounding box by a fixed percentage safely within image bounds."""
    x1, y1, x2, y2 = map(int, bbox)
    h, w = image_shape[:2]
    bw, bh = x2 - x1, y2 - y1
    pad_w, pad_h = int(bw * scale / 2), int(bh * scale / 2)
    x1 = max(0, x1 - pad_w)
    y1 = max(0, y1 - pad_h)
    x2 = min(w - 1, x2 + pad_w)
    y2 = min(h - 1, y2 + pad_h)
    return [x1, y1, x2, y2]

# ===========================================================
# Core Processing
# ===========================================================
def process_video(video_source=None, skip_frames=2):
    if video_source is None:
        video_source = "test_video.avi"

    cap = cv2.VideoCapture(video_source)
    if not cap.isOpened():
        print(f"[FATAL] Cannot open video source: {video_source}")
        return

    frame_count = 0
    tracked = {}
    seen_texts = set()

    print("[INFO] Stream started...")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("[INFO] End of video stream.")
            break

        frame_count += 1
        if frame_count % skip_frames != 0:
            continue

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # VEHICLE DETECTION
        try:
            vehicles = vehicle_detector.detect_vehicles(rgb, VEHICLE_CONFIDENCE)
        except Exception as e:
            print(f"[ERROR] Vehicle detection failed → {e}")
            continue

        rects = [v["bbox"] for v in vehicles]
        objects = tracker.update(rects)

        for (objectID, centroid), det in zip(objects.items(), vehicles):
            conf = det.get("confidence", 0.0)

            # --- Vehicle crop (expanded more loosely) ---
            x1, y1, x2, y2 = safe_expand(det["bbox"], frame.shape, scale=0.7)
            v_crop = frame[y1:y2, x1:x2]
            if v_crop is None or v_crop.size == 0:
                continue

            vehicle_id = f"V_{objectID:03d}"
            vehicle_path = os.path.join(VEHICLE_DIR, f"{vehicle_id}.jpg")

            # Save vehicle only once
            if objectID not in tracked:
                cv2.imwrite(vehicle_path, v_crop)
                tracked[objectID] = {
                    "vehicle_id": vehicle_id,
                    "vehicle_path": vehicle_path,
                    "plate_saved": False,
                    "ocr_text": "",
                }
                print(f"[VEHICLE] Saved {vehicle_id} (Conf={conf:.2f})")

            # Skip if plate already linked
            if tracked[objectID]["plate_saved"]:
                continue

            # --- Plate detection (tight crop, 50% padding max) ---
            try:
                roi_rgb = cv2.cvtColor(v_crop, cv2.COLOR_BGR2RGB)
                plates = plate_detector.detect_number_plates(roi_rgb, PLATE_CONFIDENCE)
            except Exception as e:
                print(f"[WARN] Plate detection failed → {e}")
                continue

            if not plates:
                continue

            best_plate = max(plates, key=lambda p: p["confidence"])
            px1, py1, px2, py2 = safe_expand(best_plate["bbox"], v_crop.shape, scale=0.5)
            p_crop = v_crop[py1:py2, px1:px2]
            if p_crop is None or p_crop.size == 0:
                continue

            # --- OCR ---
            try:
                prepped = preprocess_plate(p_crop)
                ocr_result = ocr_engine.extract_text_from_image(prepped)
                ocr_text = " ".join(ocr_result.get("detected_text", [])).strip()
            except Exception as e:
                print(f"[WARN] OCR failed → {e}")
                ocr_text = ""

            if not ocr_text or ocr_text in seen_texts:
                continue
            seen_texts.add(ocr_text)

            plate_id = vehicle_id  # link directly to vehicle_id
            plate_path = os.path.join(PLATE_DIR, f"{plate_id}.jpg")
            cv2.imwrite(plate_path, p_crop)

            tracked[objectID]["plate_saved"] = True
            tracked[objectID]["ocr_text"] = ocr_text

            print(f"[PLATE] Linked {plate_id} → OCR='{ocr_text}'")

            # --- POST ---
            detection = {
                "vehicle_id": vehicle_id,
                "plate_id": plate_id,
                "timestamp": datetime.now().isoformat(),
                "vehicle_conf": conf,
                "plate_conf": best_plate["confidence"],
                "ocr_text": ocr_text,
                "vehicle_path": vehicle_path,
                "plate_path": plate_path,
            }

            try:
                r = requests.post(API_DETECTION_ENDPOINT, json=detection, timeout=3)
                print(f"[POST] {plate_id} | OCR='{ocr_text}' | HTTP {r.status_code}")
            except Exception as e:
                print(f"[WARN] POST failed → {e}")

        if frame_count % 30 == 0:
            print(f"[INFO] Processed {frame_count} frames | Active IDs: {list(tracked.keys())}")

    cap.release()
    print("[INFO] Completed detection. All results saved.")


# ===========================================================
# Entry Point
# ===========================================================
if __name__ == "__main__":
    try:
        process_video(skip_frames=2)
    except KeyboardInterrupt:
        print("[INFO] Interrupted by user.")
    except Exception as e:
        print(f"[FATAL] Unhandled error → {e}")
