from __future__ import annotations

from typing import List, Optional, Tuple

import cv2
import numpy as np

from app.config import Settings
from app.schemas import FailureReason, QualityCheckResult, QualityScores


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    np_arr = np.frombuffer(image_bytes, np.uint8)
    image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("이미지를 해석할 수 없습니다.")
    return image


def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]

    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _is_card_like(w: float, h: float) -> bool:
    if w <= 0 or h <= 0:
        return False
    ratio = max(w, h) / max(min(w, h), 1e-6)
    return 1.2 <= ratio <= 2.4


def _candidate_score(contour: np.ndarray) -> float:
    area = cv2.contourArea(contour)
    rect = cv2.minAreaRect(contour)
    w, h = rect[1]
    if not _is_card_like(w, h):
        return 0.0

    box_area = max(w * h, 1.0)
    fill_ratio = min(area / box_area, 1.0)
    if fill_ratio < 0.35:
        return 0.0

    return float(area * fill_ratio)


def _prepare_edge_map(gray: np.ndarray) -> np.ndarray:
    filtered = cv2.bilateralFilter(gray, 9, 50, 50)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(filtered)

    canny = cv2.Canny(enhanced, 45, 150)
    adaptive = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        7,
    )

    merged = cv2.bitwise_or(canny, adaptive)
    merged = cv2.morphologyEx(merged, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    merged = cv2.morphologyEx(merged, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    return merged


def find_card_contour(image: np.ndarray) -> Tuple[Optional[np.ndarray], float]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = _prepare_edge_map(gray)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    image_area = float(image.shape[0] * image.shape[1])
    min_candidate_area = image_area * 0.05

    best_quad: Optional[np.ndarray] = None
    best_quad_score = 0.0

    sorted_contours = sorted(contours, key=cv2.contourArea, reverse=True)[:120] if contours else []
    for contour in sorted_contours:
        area = cv2.contourArea(contour)
        if area < min_candidate_area:
            continue

        score = _candidate_score(contour)
        if score <= 0:
            continue

        peri = cv2.arcLength(contour, True)
        for eps in (0.015, 0.025, 0.04):
            approx = cv2.approxPolyDP(contour, eps * peri, True)
            if len(approx) == 4 and score > best_quad_score:
                best_quad = approx
                best_quad_score = score
                break

    if best_quad is not None:
        area = cv2.contourArea(best_quad)
        return best_quad, float(area / image_area)

    # edge contour fallback (minAreaRect)
    best_fallback: Optional[np.ndarray] = None
    best_fallback_score = 0.0

    for contour in sorted_contours:
        area = cv2.contourArea(contour)
        if area < min_candidate_area:
            continue

        score = _candidate_score(contour)
        if score <= best_fallback_score:
            continue

        rect = cv2.minAreaRect(contour)
        box = cv2.boxPoints(rect).astype(np.int32).reshape(4, 1, 2)
        best_fallback = box
        best_fallback_score = score

    mask_contour, mask_ratio = _find_mask_based_contour(gray, image_area)
    fallback_ratio = 0.0
    if best_fallback is not None:
        fallback_ratio = float(cv2.contourArea(best_fallback) / image_area)

    # 밝기 기반 마스크가 더 card-like하게 잡히면 우선 사용
    if mask_contour is not None and mask_ratio >= fallback_ratio:
        return mask_contour, mask_ratio

    if best_fallback is None:
        return None, 0.0

    return best_fallback, fallback_ratio


def _find_mask_based_contour(gray: np.ndarray, image_area: float) -> Tuple[Optional[np.ndarray], float]:
    blurred = cv2.GaussianBlur(gray, (7, 7), 0)
    _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    best: Optional[np.ndarray] = None
    best_score = 0.0

    for mask in (binary, cv2.bitwise_not(binary)):
        work = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8), iterations=2)
        work = cv2.morphologyEx(work, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), iterations=1)

        contours, _ = cv2.findContours(work, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < image_area * 0.08 or area > image_area * 0.95:
                continue

            score = _candidate_score(contour)
            if score <= best_score:
                continue

            rect = cv2.minAreaRect(contour)
            box = cv2.boxPoints(rect).astype(np.int32).reshape(4, 1, 2)
            best = box
            best_score = score

    if best is None:
        return None, 0.0

    area = cv2.contourArea(best)
    return best, float(area / image_area)

def compute_quality(image: np.ndarray, settings: Settings) -> QualityCheckResult:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    blur_variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))

    overexposed = np.sum(gray > 245)
    total_pixels = gray.size
    glare_ratio = float(overexposed / max(total_pixels, 1))

    _, edge_area_ratio = find_card_contour(image)

    reasons: List[FailureReason] = []
    if blur_variance < settings.quality_blur_min:
        reasons.append("BLUR")
    if glare_ratio > settings.quality_glare_ratio_max:
        reasons.append("GLARE")
    if brightness < settings.brightness_low_min:
        reasons.append("LOW_LIGHT")
    if brightness > settings.brightness_high_max:
        reasons.append("TOO_BRIGHT")
    if edge_area_ratio < settings.card_edge_min_area_ratio:
        reasons.append("CROP_FAIL")

    return QualityCheckResult(
        is_pass=len(reasons) == 0,
        reasons=reasons,
        scores=QualityScores(
            blur_variance=blur_variance,
            glare_ratio=glare_ratio,
            brightness=brightness,
            edge_area_ratio=edge_area_ratio,
        ),
    )


def perspective_transform(image: np.ndarray, contour: np.ndarray) -> np.ndarray:
    pts = contour.reshape(4, 2).astype("float32")
    rect = _order_points(pts)

    (tl, tr, br, bl) = rect
    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_width = max(int(max(width_a, width_b)), 1)

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_height = max(int(max(height_a, height_b)), 1)

    dst = np.array(
        [
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1],
        ],
        dtype="float32",
    )

    matrix = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(image, matrix, (max_width, max_height))
    return warped
