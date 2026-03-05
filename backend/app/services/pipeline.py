from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.config import Settings
from app.schemas import FieldOutput, OcrProcessResponse
from app.services.audit import write_audit_log
from app.services.ocr.factory import get_ocr_provider
from app.services.policy import SOFT_QUALITY_REASONS, decide_policy
from app.services.postprocess import FIELD_KEYS, mask_sensitive_value, parse_fields
from app.services.preprocessing import preprocess_for_ocr
from app.services.quality import compute_quality, decode_image_bytes
from app.services.storage import cleanup_expired_raw_images, save_raw_image_if_enabled


def _empty_fields() -> Dict[str, FieldOutput]:
    return {k: FieldOutput() for k in FIELD_KEYS}


def _should_attempt_ocr(quality_reasons: list[str]) -> bool:
    if not quality_reasons:
        return True
    return all(reason in SOFT_QUALITY_REASONS for reason in quality_reasons)


def _field_score(fields: Dict[str, FieldOutput], required_keys: list[str]) -> float:
    valid = [fields.get(k, FieldOutput()) for k in required_keys]
    valid_count = sum(1 for f in valid if f.valid_format and f.text)
    conf_sum = sum(f.confidence for f in valid if f.valid_format and f.text)
    return valid_count * 10.0 + conf_sum


def run_ocr_pipeline(
    *,
    image_bytes: bytes,
    settings: Settings,
    db: Session,
    provider_name: Optional[str] = None,
    engine_name: Optional[str] = None,
    retry_count: int = 0,
    mask_output: bool = True,
) -> OcrProcessResponse:
    started = time.perf_counter()
    job_id = uuid.uuid4().hex

    cleanup_expired_raw_images(settings)
    image = decode_image_bytes(image_bytes)
    quality = compute_quality(image, settings)

    fields = _empty_fields()
    used_provider_name = provider_name or settings.ocr_provider
    used_engine_name = engine_name or settings.ocr_engine

    if _should_attempt_ocr(quality.reasons):
        preprocess = preprocess_for_ocr(image=image, settings=settings, job_id=job_id)
        provider = get_ocr_provider(settings=settings, provider_name=provider_name, engine_name=engine_name)
        used_engine_name = getattr(provider, "engine", used_engine_name)

        # 1) 기본: 전처리된 OCR 이미지 + ROI
        primary = provider.extract_fields(preprocess.ocr_ready, preprocess.rois)
        used_provider_name = primary.provider_name
        best_fields = parse_fields(primary.raw_text, primary.tokens)
        best_score = _field_score(best_fields, settings.required_fields_list)

        # 2) fallback: rectified 컬러 이미지
        rectified_ext = provider.extract_fields(preprocess.rectified, None)
        rectified_fields = parse_fields(rectified_ext.raw_text, rectified_ext.tokens)
        rectified_score = _field_score(rectified_fields, settings.required_fields_list)
        if rectified_score > best_score:
            best_fields = rectified_fields
            best_score = rectified_score

        # 3) fallback: 원본 이미지 (원근 보정 실패/오검출 대응)
        original_ext = provider.extract_fields(image, None)
        original_fields = parse_fields(original_ext.raw_text, original_ext.tokens)
        original_score = _field_score(original_fields, settings.required_fields_list)
        if original_score > best_score:
            best_fields = original_fields

        fields = best_fields

    decision, policy_reasons = decide_policy(quality=quality, fields=fields, settings=settings)

    if mask_output:
        for key, item in fields.items():
            item.text = mask_sensitive_value(key, item.text)

    latency_ms = (time.perf_counter() - started) * 1000.0

    raw_image_stored = save_raw_image_if_enabled(image=image, job_id=job_id, settings=settings)

    failure_reasons = list(dict.fromkeys([*quality.reasons, *policy_reasons]))

    write_audit_log(
        db=db,
        job_id=job_id,
        provider=used_provider_name,
        engine=used_engine_name,
        decision=decision,
        failure_reasons=failure_reasons,
        latency_ms=latency_ms,
        blur_variance=quality.scores.blur_variance,
        glare_ratio=quality.scores.glare_ratio,
        brightness=quality.scores.brightness,
        edge_area_ratio=quality.scores.edge_area_ratio,
        retry_count=retry_count,
        raw_image_stored=raw_image_stored,
    )

    return OcrProcessResponse(
        job_id=job_id,
        provider=used_provider_name,
        engine=used_engine_name,
        decision=decision,
        quality=quality,
        fields=fields,
        failure_reasons=failure_reasons,
        latency_ms=latency_ms,
        created_at=datetime.utcnow(),
        masked=mask_output,
        raw_image_stored=raw_image_stored,
    )
