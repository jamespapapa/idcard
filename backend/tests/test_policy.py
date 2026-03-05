from app.config import Settings
from app.schemas import FieldOutput, QualityCheckResult, QualityScores
from app.services.policy import decide_policy


def _quality(pass_ok: bool) -> QualityCheckResult:
    return QualityCheckResult(
        is_pass=pass_ok,
        reasons=[] if pass_ok else ["BLUR"],
        scores=QualityScores(blur_variance=200.0, glare_ratio=0.01, brightness=120.0, edge_area_ratio=0.3),
    )


def test_policy_pass() -> None:
    settings = Settings(pass_confidence_threshold=0.8, review_confidence_threshold=0.6)
    fields = {
        "name": FieldOutput(text="가온빛", confidence=0.9, valid_format=True),
        "rrn_or_dob": FieldOutput(text="900101-1234567", confidence=0.88, valid_format=True),
        "issue_date": FieldOutput(text="2024-01-02", confidence=0.9, valid_format=True),
        "issuer": FieldOutput(text="한빛시청장", confidence=0.85, valid_format=True),
    }
    decision, reasons = decide_policy(_quality(True), fields, settings)
    assert decision == "PASS"
    assert reasons == []


def test_policy_retry_on_quality_fail() -> None:
    settings = Settings()
    decision, reasons = decide_policy(_quality(False), {}, settings)
    assert decision == "RETRY"
    assert "BLUR" in reasons


def test_policy_review_on_borderline_confidence() -> None:
    settings = Settings(pass_confidence_threshold=0.9, review_confidence_threshold=0.6)
    fields = {
        "name": FieldOutput(text="가온빛", confidence=0.7, valid_format=True),
        "rrn_or_dob": FieldOutput(text="900101-1234567", confidence=0.71, valid_format=True),
        "issue_date": FieldOutput(text="2024-01-02", confidence=0.72, valid_format=True),
        "issuer": FieldOutput(text="한빛시청장", confidence=0.69, valid_format=True),
    }
    decision, _ = decide_policy(_quality(True), fields, settings)
    assert decision == "REVIEW"
