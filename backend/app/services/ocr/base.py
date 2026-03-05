from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List

import numpy as np


@dataclass
class OcrToken:
    text: str
    confidence: float
    bbox: list[int]  # [x, y, w, h]


@dataclass
class OcrExtraction:
    provider_name: str
    raw_text: str
    tokens: List[OcrToken] = field(default_factory=list)


class OcrProvider(ABC):
    name: str

    @abstractmethod
    def extract_fields(self, image: np.ndarray, roi_images: dict[str, np.ndarray] | None = None) -> OcrExtraction:
        raise NotImplementedError
