from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from app.config import Settings


def save_raw_image_if_enabled(image: np.ndarray, job_id: str, settings: Settings) -> bool:
    if not settings.store_raw_images:
        return False

    target_dir = Path(settings.raw_image_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{job_id}.jpg"
    cv2.imwrite(str(out_path), image)
    return True


def cleanup_expired_raw_images(settings: Settings) -> int:
    target_dir = Path(settings.raw_image_dir)
    if not target_dir.exists():
        return 0

    now = datetime.utcnow()
    ttl = timedelta(hours=settings.raw_image_retention_hours)
    removed = 0

    for path in target_dir.glob("*.jpg"):
        modified = datetime.utcfromtimestamp(path.stat().st_mtime)
        if now - modified > ttl:
            path.unlink(missing_ok=True)
            removed += 1

    return removed
