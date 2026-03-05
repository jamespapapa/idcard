from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Iterable, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog
from app.schemas import MetricsSummary


def write_audit_log(
    db: Session,
    *,
    job_id: str,
    provider: str,
    engine: str,
    decision: str,
    failure_reasons: Iterable[str],
    latency_ms: float,
    blur_variance: float,
    glare_ratio: float,
    brightness: float,
    edge_area_ratio: float,
    retry_count: int,
    raw_image_stored: bool,
) -> None:
    log = AuditLog(
        job_id=job_id,
        created_at=datetime.utcnow(),
        provider=provider,
        engine=engine,
        decision=decision,
        failure_reasons=",".join(failure_reasons),
        latency_ms=latency_ms,
        blur_variance=blur_variance,
        glare_ratio=glare_ratio,
        brightness=brightness,
        edge_area_ratio=edge_area_ratio,
        retry_count=retry_count,
        raw_image_stored=raw_image_stored,
    )
    db.add(log)
    db.commit()


def read_metrics_summary(db: Session) -> MetricsSummary:
    total = db.scalar(select(func.count(AuditLog.id))) or 0
    pass_count = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.decision == "PASS")) or 0
    review_count = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.decision == "REVIEW")) or 0
    retry_count = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.decision == "RETRY")) or 0
    avg_latency = db.scalar(select(func.avg(AuditLog.latency_ms))) or 0.0

    rows = db.scalars(select(AuditLog.failure_reasons)).all()
    counts: Counter[str] = Counter()
    for item in rows:
        if not item:
            continue
        for reason in item.split(","):
            reason = reason.strip()
            if reason:
                counts[reason] += 1

    return MetricsSummary(
        total_jobs=int(total),
        pass_count=int(pass_count),
        review_count=int(review_count),
        retry_count=int(retry_count),
        avg_latency_ms=float(avg_latency),
        by_failure_reason=dict(counts),
    )
