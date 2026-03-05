from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

FailureReason = Literal[
    "BLUR",
    "GLARE",
    "CROP_FAIL",
    "LOW_LIGHT",
    "TOO_BRIGHT",
    "OCR_PARSE_FAIL",
    "LOW_CONFIDENCE",
    "FORMAT_INVALID",
]
DecisionType = Literal["PASS", "REVIEW", "RETRY"]


class BBox(BaseModel):
    x: int
    y: int
    w: int
    h: int


class FieldOutput(BaseModel):
    text: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    bboxes: List[BBox] = Field(default_factory=list)
    valid_format: bool = False


class QualityScores(BaseModel):
    blur_variance: float
    glare_ratio: float
    brightness: float
    edge_area_ratio: float


class QualityCheckResult(BaseModel):
    is_pass: bool
    reasons: List[FailureReason] = Field(default_factory=list)
    scores: QualityScores


class OcrProcessResponse(BaseModel):
    job_id: str
    provider: str
    engine: str
    decision: DecisionType
    quality: QualityCheckResult
    fields: Dict[str, FieldOutput]
    failure_reasons: List[FailureReason] = Field(default_factory=list)
    latency_ms: float
    created_at: datetime
    masked: bool
    raw_image_stored: bool


class OcrEngineOption(BaseModel):
    value: str
    label: str
    installed: bool = True
    note: str | None = None


class OcrProviderOption(BaseModel):
    value: str
    label: str
    engines: List[OcrEngineOption]


class OcrEngineCatalogResponse(BaseModel):
    providers: List[OcrProviderOption]
    default_provider: str
    default_engine: str


class EvalRequest(BaseModel):
    dataset_dir: Optional[str] = None
    provider: Optional[str] = None


class EvalSummary(BaseModel):
    total_documents: int
    document_success_rate: float
    field_exact_match_accuracy: Dict[str, float]
    average_retries_per_success: float
    latency_p50_ms: float
    latency_p95_ms: float
    confusion_by_failure_type: Dict[str, int]
    report_json_path: str
    report_md_path: str


class SyntheticGenerateRequest(BaseModel):
    count: int = Field(default=20, ge=1, le=500)
    seed: int = 7


class MetricsSummary(BaseModel):
    total_jobs: int
    pass_count: int
    review_count: int
    retry_count: int
    avg_latency_ms: float
    by_failure_reason: Dict[str, int]
