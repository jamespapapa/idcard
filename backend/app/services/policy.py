from __future__ import annotations

from typing import Dict, List, Tuple

from app.config import Settings
from app.schemas import DecisionType, FailureReason, FieldOutput, QualityCheckResult


SOFT_QUALITY_REASONS = {"CROP_FAIL"}


def decide_policy(
    quality: QualityCheckResult,
    fields: Dict[str, FieldOutput],
    settings: Settings,
) -> Tuple[DecisionType, List[FailureReason]]:
    reasons: List[FailureReason] = []

    required_keys = settings.required_fields_list
    required_fields = [fields.get(k, FieldOutput()) for k in required_keys]

    all_valid = all(f.valid_format and f.text for f in required_fields)
    all_pass_conf = all(f.confidence >= settings.pass_confidence_threshold for f in required_fields)
    valid_count = sum(1 for f in required_fields if f.valid_format and f.text)
    borderline_count = sum(1 for f in required_fields if f.confidence >= settings.review_confidence_threshold)

    # 품질 실패라도 CROP_FAIL 단독이면 OCR 결과를 반영해서 REVIEW까지는 허용
    if not quality.is_pass:
        hard_quality_reasons = [r for r in quality.reasons if r not in SOFT_QUALITY_REASONS]
        if hard_quality_reasons:
            return "RETRY", list(dict.fromkeys(quality.reasons))

        if all_valid and all_pass_conf:
            return "REVIEW", ["CROP_FAIL"]

        if valid_count >= max(2, len(required_fields) - 1) and borderline_count >= max(2, len(required_fields) - 1):
            return "REVIEW", ["CROP_FAIL", "LOW_CONFIDENCE"]

        reasons.extend(["CROP_FAIL", "OCR_PARSE_FAIL"])
        if any(not f.valid_format and f.text for f in required_fields):
            reasons.append("FORMAT_INVALID")
        if any(f.confidence < settings.review_confidence_threshold for f in required_fields):
            reasons.append("LOW_CONFIDENCE")
        return "RETRY", list(dict.fromkeys(reasons))

    if all_valid and all_pass_conf:
        return "PASS", []

    if valid_count >= max(2, len(required_fields) - 1) and borderline_count >= max(2, len(required_fields) - 1):
        reasons.append("LOW_CONFIDENCE")
        return "REVIEW", reasons

    if valid_count < len(required_fields):
        reasons.append("OCR_PARSE_FAIL")

    if any(not f.valid_format and f.text for f in required_fields):
        reasons.append("FORMAT_INVALID")

    if any(f.confidence < settings.review_confidence_threshold for f in required_fields):
        reasons.append("LOW_CONFIDENCE")

    return "RETRY", list(dict.fromkeys(reasons))
