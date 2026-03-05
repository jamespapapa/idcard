from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "K-ID OCR PoC"
    env: str = "dev"

    data_dir: Path = Path("./data")
    sqlite_path: Path = Path("./data/poc_logs.db")
    raw_image_dir: Path = Path("./data/raw_images")
    debug_image_dir: Path = Path("./data/debug_images")
    eval_dir: Path = Path("./data/eval")

    store_raw_images: bool = False
    raw_image_retention_hours: int = 24
    save_debug_images: bool = False

    ocr_provider: str = "local_baseline"
    ocr_engine: str = "tesseract"  # tesseract | easyocr

    quality_blur_min: float = 120.0
    quality_glare_ratio_max: float = 0.08
    brightness_low_min: float = 70.0
    brightness_high_max: float = 230.0
    card_edge_min_area_ratio: float = 0.08

    pass_confidence_threshold: float = 0.85
    review_confidence_threshold: float = 0.65
    required_fields: str = "name,rrn_or_dob,issue_date,issuer"

    max_upload_mb: int = 10
    cors_origins: str = "http://localhost:3000"

    synthetic_default_count: int = 40
    synthetic_seed: int = 7

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("data_dir", "sqlite_path", "raw_image_dir", "debug_image_dir", "eval_dir", mode="before")
    @classmethod
    def _to_path(cls, value: str | Path) -> Path:
        return Path(value)

    @property
    def required_fields_list(self) -> List[str]:
        return [x.strip() for x in self.required_fields.split(",") if x.strip()]

    @property
    def cors_origins_list(self) -> List[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
