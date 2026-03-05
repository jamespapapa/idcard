from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    provider: Mapped[str] = mapped_column(String(64))
    engine: Mapped[str] = mapped_column(String(64), default="")
    decision: Mapped[str] = mapped_column(String(16), index=True)
    failure_reasons: Mapped[str] = mapped_column(Text, default="")

    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    blur_variance: Mapped[float] = mapped_column(Float, default=0.0)
    glare_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    brightness: Mapped[float] = mapped_column(Float, default=0.0)
    edge_area_ratio: Mapped[float] = mapped_column(Float, default=0.0)

    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    raw_image_stored: Mapped[bool] = mapped_column(Boolean, default=False)
