from __future__ import annotations

from random import Random
from typing import Dict

import numpy as np

from app.services.ocr.base import OcrExtraction, OcrProvider
from app.services.ocr.local_baseline import LocalBaselineProvider


class MockVendorProvider(OcrProvider):
    """외부 벤더 API 응답 스키마를 흉내 내는 Mock Provider."""

    name = "mock_vendor"

    def __init__(self, seed: int = 13, engine: str = "mock_default") -> None:
        self.random = Random(seed)
        self.local = LocalBaselineProvider(engine="tesseract")
        self.engine = engine

    def extract_fields(self, image: np.ndarray, roi_images: Dict[str, np.ndarray] | None = None) -> OcrExtraction:
        base = self.local.extract_fields(image=image, roi_images=roi_images)

        adjusted = []
        for token in base.tokens:
            noise = self.random.uniform(-0.08, 0.05)
            new_conf = min(max(token.confidence + noise, 0.1), 0.99)
            token.confidence = float(new_conf)
            adjusted.append(token)

        # 외부 API의 provider_name이 다를 수 있으므로 별도 이름 사용
        return OcrExtraction(provider_name=self.name, raw_text=base.raw_text, tokens=adjusted)
