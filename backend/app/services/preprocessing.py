from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

import cv2
import numpy as np

from app.config import Settings
from app.services.quality import find_card_contour, perspective_transform


@dataclass
class PreprocessResult:
    rectified: np.ndarray
    ocr_ready: np.ndarray
    rois: Dict[str, np.ndarray]
    debug_paths: Dict[str, str]


def split_rois(rectified: np.ndarray) -> Dict[str, np.ndarray]:
    h, w = rectified.shape[:2]

    # 주민등록증 계열 기본 ROI
    rois = {
        "name": rectified[int(0.17 * h) : int(0.34 * h), int(0.12 * w) : int(0.75 * w)],
        "rrn_or_dob": rectified[int(0.30 * h) : int(0.50 * h), int(0.12 * w) : int(0.82 * w)],
        "issue_date": rectified[int(0.50 * h) : int(0.67 * h), int(0.12 * w) : int(0.82 * w)],
        "issuer": rectified[int(0.62 * h) : int(0.88 * h), int(0.12 * w) : int(0.94 * w)],
    }

    # 운전면허증 계열 보조 ROI (필드가 우측/하단으로 치우친 레이아웃 대응)
    rois.update(
        {
            "dl_name": rectified[int(0.30 * h) : int(0.46 * h), int(0.36 * w) : int(0.72 * w)],
            "dl_rrn": rectified[int(0.36 * h) : int(0.56 * h), int(0.35 * w) : int(0.85 * w)],
            "dl_issue_date": rectified[int(0.78 * h) : int(0.96 * h), int(0.35 * w) : int(0.72 * w)],
            "dl_issuer": rectified[int(0.76 * h) : int(0.98 * h), int(0.58 * w) : int(0.98 * w)],
        }
    )

    return rois


def preprocess_for_ocr(
    image: np.ndarray,
    settings: Settings,
    job_id: str,
) -> PreprocessResult:
    contour, _ = find_card_contour(image)
    rectified = perspective_transform(image, contour) if contour is not None else image.copy()

    denoised = cv2.fastNlMeansDenoisingColored(rectified, None, 10, 10, 7, 21)

    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l)
    enhanced = cv2.cvtColor(cv2.merge((l_clahe, a, b)), cv2.COLOR_LAB2BGR)

    sharpen_kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
    sharpened = cv2.filter2D(enhanced, -1, sharpen_kernel)

    gray = cv2.cvtColor(sharpened, cv2.COLOR_BGR2GRAY)
    thresholded = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )

    rois = split_rois(rectified)

    debug_paths: Dict[str, str] = {}
    if settings.save_debug_images:
        debug_root = Path(settings.debug_image_dir)
        debug_root.mkdir(parents=True, exist_ok=True)

        outputs = {
            "rectified": rectified,
            "denoised": denoised,
            "enhanced": enhanced,
            "sharpened": sharpened,
            "thresholded": thresholded,
        }

        for stage, img in outputs.items():
            path = debug_root / f"{job_id}_{stage}.png"
            cv2.imwrite(str(path), img)
            debug_paths[stage] = str(path)

    return PreprocessResult(rectified=rectified, ocr_ready=thresholded, rois=rois, debug_paths=debug_paths)
