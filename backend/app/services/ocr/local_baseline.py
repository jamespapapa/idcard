from __future__ import annotations

from typing import Dict, List, Tuple

import cv2
import numpy as np
import pytesseract

from app.services.ocr.base import OcrExtraction, OcrProvider, OcrToken


class LocalBaselineProvider(OcrProvider):
    name = "local_baseline"

    def __init__(self, engine: str = "tesseract") -> None:
        self.engine = engine
        self._easy_reader = None

    def _resize_for_ocr(self, image: np.ndarray, target_min: int = 1400) -> np.ndarray:
        if image is None or image.size == 0:
            return image

        h, w = image.shape[:2]
        longest = max(h, w)

        scale = 1.0
        if longest < target_min:
            scale = target_min / longest
        elif longest > 2600:
            scale = 2600 / longest

        if abs(scale - 1.0) < 0.01:
            return image

        new_w = max(int(w * scale), 1)
        new_h = max(int(h * scale), 1)
        interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        return cv2.resize(image, (new_w, new_h), interpolation=interp)

    def _extract_tesseract_single(self, image: np.ndarray, psm: int) -> OcrExtraction:
        config = f"--oem 1 --psm {psm} -c preserve_interword_spaces=1"
        data = pytesseract.image_to_data(
            image,
            lang="kor+eng",
            config=config,
            output_type=pytesseract.Output.DICT,
        )

        tokens: List[OcrToken] = []
        for i, text in enumerate(data.get("text", [])):
            text = text.strip()
            if not text:
                continue
            conf_raw = data.get("conf", ["0"])[i]
            try:
                conf = max(float(conf_raw), 0.0) / 100.0
            except (ValueError, TypeError):
                conf = 0.0

            token = OcrToken(
                text=text,
                confidence=min(conf, 1.0),
                bbox=[
                    int(data.get("left", [0])[i]),
                    int(data.get("top", [0])[i]),
                    int(data.get("width", [0])[i]),
                    int(data.get("height", [0])[i]),
                ],
            )
            tokens.append(token)

        raw_text = "\n".join([t.text for t in tokens])
        return OcrExtraction(provider_name=self.name, raw_text=raw_text, tokens=tokens)

    def _extract_with_tesseract(self, image: np.ndarray, *, roi_mode: bool = False) -> OcrExtraction:
        prepared = self._resize_for_ocr(image, target_min=1200 if roi_mode else 1400)
        psm_values = self._select_tesseract_psm(roi_mode=roi_mode)

        merged_tokens: List[OcrToken] = []
        raw_chunks: List[str] = []
        for psm in psm_values:
            ext = self._extract_tesseract_single(prepared, psm)
            if ext.raw_text:
                raw_chunks.append(ext.raw_text)
            merged_tokens.extend(ext.tokens)

        # dedupe by text+bbox
        dedup: dict[Tuple[str, int, int, int, int], OcrToken] = {}
        for token in merged_tokens:
            key = (token.text, token.bbox[0], token.bbox[1], token.bbox[2], token.bbox[3])
            saved = dedup.get(key)
            if saved is None or token.confidence > saved.confidence:
                dedup[key] = token

        return OcrExtraction(provider_name=self.name, raw_text="\n".join(raw_chunks), tokens=list(dedup.values()))

    def _select_tesseract_psm(self, *, roi_mode: bool) -> List[int]:
        if self.engine == "tesseract_psm6":
            return [6]
        if self.engine == "tesseract_psm11":
            return [11]
        return [6, 11] if roi_mode else [6]

    def _extract_with_easyocr(self, image: np.ndarray) -> OcrExtraction:
        try:
            import easyocr  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "easyocr가 설치되어 있지 않습니다. OCR_ENGINE=tesseract 또는 easyocr 설치 필요"
            ) from exc

        if self._easy_reader is None:
            self._easy_reader = easyocr.Reader(["ko", "en"], gpu=False)

        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        results = self._easy_reader.readtext(rgb)

        tokens: List[OcrToken] = []
        for points, text, score in results:
            if not text:
                continue
            xs = [int(p[0]) for p in points]
            ys = [int(p[1]) for p in points]
            x, y = min(xs), min(ys)
            w, h = max(xs) - x, max(ys) - y
            tokens.append(OcrToken(text=text.strip(), confidence=float(score), bbox=[x, y, w, h]))

        raw_text = "\n".join([t.text for t in tokens])
        return OcrExtraction(provider_name=self.name, raw_text=raw_text, tokens=tokens)

    def _run_engine(self, image: np.ndarray, *, roi_mode: bool = False) -> OcrExtraction:
        if self.engine == "easyocr":
            return self._extract_with_easyocr(self._resize_for_ocr(image, target_min=1200 if roi_mode else 1400))
        return self._extract_with_tesseract(image, roi_mode=roi_mode)

    def extract_fields(self, image: np.ndarray, roi_images: Dict[str, np.ndarray] | None = None) -> OcrExtraction:
        base_result = self._run_engine(image, roi_mode=False)
        raw_chunks = [base_result.raw_text] if base_result.raw_text else []
        merged_tokens = list(base_result.tokens)

        # ROI는 보조 OCR로 사용하고, 전체 이미지 OCR을 기본으로 유지하여 레이아웃 편차 대응
        if roi_images:
            for key in sorted(roi_images.keys()):
                roi = roi_images.get(key)
                if roi is None or roi.size == 0:
                    continue

                if len(roi.shape) == 2:
                    roi = cv2.cvtColor(roi, cv2.COLOR_GRAY2BGR)

                roi_result = self._run_engine(roi, roi_mode=True)
                if roi_result.raw_text:
                    raw_chunks.append(f"{key}: {roi_result.raw_text}")
                merged_tokens.extend(roi_result.tokens)

        # 동일 토큰 중복 제거
        dedup: dict[Tuple[str, int, int, int, int], OcrToken] = {}
        for token in merged_tokens:
            key = (token.text, token.bbox[0], token.bbox[1], token.bbox[2], token.bbox[3])
            saved = dedup.get(key)
            if saved is None or token.confidence > saved.confidence:
                dedup[key] = token

        return OcrExtraction(
            provider_name=self.name,
            raw_text="\n".join(raw_chunks),
            tokens=list(dedup.values()),
        )
