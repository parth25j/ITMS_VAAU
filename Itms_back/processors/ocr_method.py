import cv2
import numpy as np
import re
import os
import easyocr


class SimpleOCRProcessor:
    def __init__(self):
        """
        Clean OCR processor using EasyOCR only.
        """
        self.reader = easyocr.Reader(['en'])
        os.makedirs("debug", exist_ok=True)
        print("[INFO] EasyOCR initialized (language: English)")

    # -----------------------------------------------------------
    # Preprocessing before OCR
    # -----------------------------------------------------------
    def _preprocess(self, img):
        if img is None or img.size == 0:
            return None

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (0, 0), fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
        gray = cv2.bilateralFilter(gray, 9, 75, 75)
        gray = cv2.equalizeHist(gray)

        # Sharpen and binarize
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        sharp = cv2.filter2D(gray, -1, kernel)
        thresh = cv2.adaptiveThreshold(
            sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 31, 9
        )

        cv2.imwrite("debug/ocr_preprocessed.jpg", thresh)
        return thresh

    # -----------------------------------------------------------
    # EasyOCR-only inference
    # -----------------------------------------------------------
    def extract_text_from_image(self, img):
        processed = self._preprocess(img)
        if processed is None:
            return {"detected_text": ["EMPTY"], "confidence_scores": [0.0]}

        try:
            results = self.reader.readtext(processed)
            texts, confs = [], []

            for box, txt, conf in results:
                txt = txt.upper()
                txt = re.sub(r"[^A-Z0-9]", "", txt)
                if txt:
                    texts.append(txt)
                    confs.append(conf)

            if not texts:
                print("[WARN] EasyOCR found no text.")
                return {"detected_text": ["NO_TEXT"], "confidence_scores": [0.0]}

            combined = "".join(texts)
            avg_conf = float(np.mean(confs)) if confs else 0.0

            print(f"[EasyOCR] Raw: {combined} (Conf={avg_conf:.2f})")
            return {"detected_text": [combined], "confidence_scores": [avg_conf]}

        except Exception as e:
            print(f"[ERROR] EasyOCR failed → {e}")
            return {"detected_text": ["ERROR"], "confidence_scores": [0.0]}
