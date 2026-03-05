from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import Base, engine, get_db
from app.schemas import (
    EvalRequest,
    EvalSummary,
    MetricsSummary,
    OcrEngineCatalogResponse,
    OcrProcessResponse,
    SyntheticGenerateRequest,
)
from app.services.audit import read_metrics_summary
from app.services.evaluation import run_evaluation
from app.services.ocr.factory import get_engine_catalog
from app.services.pipeline import run_ocr_pipeline
from app.services.synthetic import generate_synthetic_dataset

app = FastAPI(title="K-ID OCR PoC API", version="0.1.0")


@app.on_event("startup")
def on_startup() -> None:
    settings = get_settings()
    for d in [settings.data_dir, settings.raw_image_dir, settings.debug_image_dir, settings.eval_dir]:
        Path(d).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_schema_compat()


def _ensure_schema_compat() -> None:
    inspector = inspect(engine)
    if "audit_logs" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("audit_logs")}
    with engine.begin() as conn:
        if "engine" not in columns:
            conn.execute(text("ALTER TABLE audit_logs ADD COLUMN engine VARCHAR(64) DEFAULT ''"))


settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/v1/ocr/process", response_model=OcrProcessResponse)
async def process_ocr(
    image: UploadFile = File(...),
    provider: Optional[str] = Form(default=None),
    ocr_engine: Optional[str] = Form(default=None),
    retry_count: int = Form(default=0),
    mask_output: bool = Form(default=True),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OcrProcessResponse:
    body = await image.read()
    if not body:
        raise HTTPException(status_code=400, detail="이미지 파일이 비어 있습니다.")

    if len(body) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"최대 업로드 크기 {settings.max_upload_mb}MB를 초과했습니다.")

    try:
        result = run_ocr_pipeline(
            image_bytes=body,
            settings=settings,
            db=db,
            provider_name=provider,
            engine_name=ocr_engine,
            retry_count=retry_count,
            mask_output=mask_output,
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/v1/metrics/summary", response_model=MetricsSummary)
def metrics_summary(db: Session = Depends(get_db)) -> MetricsSummary:
    return read_metrics_summary(db)


@app.get("/api/v1/ocr/engines", response_model=OcrEngineCatalogResponse)
def get_ocr_engines(settings: Settings = Depends(get_settings)) -> OcrEngineCatalogResponse:
    return get_engine_catalog(settings)


@app.post("/api/v1/eval/generate")
def generate_synthetic(
    request: SyntheticGenerateRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    records = generate_synthetic_dataset(settings=settings, count=request.count, seed=request.seed)
    return {
        "dataset_dir": str(Path(settings.eval_dir) / "dataset"),
        "generated": len(records),
    }


@app.post("/api/v1/eval/run", response_model=EvalSummary)
def run_eval(
    request: EvalRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EvalSummary:
    dataset_dir = Path(request.dataset_dir) if request.dataset_dir else Path(settings.eval_dir) / "dataset"
    if not dataset_dir.exists() or not (dataset_dir / "labels").exists():
        generate_synthetic_dataset(
            settings=settings,
            count=settings.synthetic_default_count,
            seed=settings.synthetic_seed,
            output_dir=dataset_dir,
        )

    report = run_evaluation(settings=settings, db=db, dataset_dir=dataset_dir, provider=request.provider)
    return EvalSummary(**report)
