import cv2
import numpy as np

from app.config import Settings
from app.services.quality import compute_quality, find_card_contour


def _make_card_like_image() -> np.ndarray:
    img = np.full((600, 900, 3), 255, dtype=np.uint8)
    cv2.rectangle(img, (120, 90), (780, 500), (20, 20, 20), 4)
    cv2.putText(img, "ID", (380, 300), cv2.FONT_HERSHEY_SIMPLEX, 4, (30, 30, 30), 6)
    return img


def test_find_card_contour_detects_quad() -> None:
    img = _make_card_like_image()
    contour, ratio = find_card_contour(img)
    assert contour is not None
    assert len(contour) == 4
    assert ratio > 0.2


def test_blur_quality_score_drops_after_blur() -> None:
    base = _make_card_like_image()
    blurred = cv2.GaussianBlur(base, (15, 15), 5)

    settings = Settings(quality_blur_min=80.0)
    quality_base = compute_quality(base, settings)
    quality_blur = compute_quality(blurred, settings)

    assert quality_base.scores.blur_variance > quality_blur.scores.blur_variance
