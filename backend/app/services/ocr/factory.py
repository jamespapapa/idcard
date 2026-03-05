from __future__ import annotations

import importlib.util
from typing import List

from app.config import Settings
from app.schemas import OcrEngineCatalogResponse, OcrEngineOption, OcrProviderOption
from app.services.ocr.base import OcrProvider
from app.services.ocr.local_baseline import LocalBaselineProvider
from app.services.ocr.mock_vendor import MockVendorProvider


LOCAL_ENGINE_LABELS = {
    "tesseract": "Tesseract (기본)",
    "tesseract_psm6": "Tesseract PSM6 (문단)",
    "tesseract_psm11": "Tesseract PSM11 (희소 텍스트)",
    "easyocr": "EasyOCR (옵션)",
}


def get_ocr_provider(
    settings: Settings,
    provider_name: str | None = None,
    engine_name: str | None = None,
) -> OcrProvider:
    selected = provider_name or settings.ocr_provider
    if selected == "mock_vendor":
        selected_engine = engine_name or "mock_default"
        if selected_engine != "mock_default":
            raise ValueError(f"지원하지 않는 mock_vendor 엔진입니다: {selected_engine}")
        return MockVendorProvider(engine=selected_engine)

    if selected != "local_baseline":
        raise ValueError(f"지원하지 않는 OCR provider입니다: {selected}")

    local_engine = engine_name or settings.ocr_engine
    supported_local_engines = set(LOCAL_ENGINE_LABELS.keys())
    if local_engine not in supported_local_engines:
        raise ValueError(f"지원하지 않는 local_baseline 엔진입니다: {local_engine}")

    if local_engine == "easyocr" and importlib.util.find_spec("easyocr") is None:
        raise ValueError("easyocr 엔진은 현재 설치되어 있지 않습니다.")

    return LocalBaselineProvider(engine=local_engine)


def get_engine_catalog(settings: Settings) -> OcrEngineCatalogResponse:
    easyocr_installed = importlib.util.find_spec("easyocr") is not None

    local_engines: List[OcrEngineOption] = []
    for key, label in LOCAL_ENGINE_LABELS.items():
        installed = True
        note = None
        if key == "easyocr" and not easyocr_installed:
            installed = False
            note = "easyocr 패키지 설치 필요"
        local_engines.append(OcrEngineOption(value=key, label=label, installed=installed, note=note))

    providers = [
        OcrProviderOption(
            value="local_baseline",
            label="Local Baseline",
            engines=local_engines,
        ),
        OcrProviderOption(
            value="mock_vendor",
            label="Mock Vendor",
            engines=[
                OcrEngineOption(
                    value="mock_default",
                    label="Mock Vendor Default",
                    installed=True,
                    note="외부 벤더 응답 포맷 시뮬레이션",
                )
            ],
        ),
    ]

    default_engine = settings.ocr_engine
    if default_engine == "easyocr" and not easyocr_installed:
        default_engine = "tesseract"
    if settings.ocr_provider == "mock_vendor":
        default_engine = "mock_default"

    return OcrEngineCatalogResponse(
        providers=providers,
        default_provider=settings.ocr_provider,
        default_engine=default_engine,
    )
