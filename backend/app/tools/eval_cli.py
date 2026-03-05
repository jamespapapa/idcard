from __future__ import annotations

import argparse
from pathlib import Path

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.services.evaluation import run_evaluation
from app.services.synthetic import generate_synthetic_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="K-ID OCR PoC 평가 도구")
    parser.add_argument("--dataset-dir", type=str, default="", help="평가 데이터셋 루트 경로")
    parser.add_argument("--count", type=int, default=40, help="데이터셋 자동 생성 개수")
    parser.add_argument("--seed", type=int, default=7, help="랜덤 시드")
    parser.add_argument("--provider", type=str, default="", help="OCR provider 이름")
    parser.add_argument("--generate", action="store_true", help="평가 전 합성 데이터 생성")

    args = parser.parse_args()
    settings = get_settings()
    Base.metadata.create_all(bind=engine)

    dataset_dir = Path(args.dataset_dir) if args.dataset_dir else Path(settings.eval_dir) / "dataset"
    if args.generate or not dataset_dir.exists():
        generate_synthetic_dataset(settings=settings, count=args.count, seed=args.seed, output_dir=dataset_dir)

    with SessionLocal() as db:
        report = run_evaluation(
            settings=settings,
            db=db,
            dataset_dir=dataset_dir,
            provider=args.provider or None,
        )

    print("\n=== OCR Evaluation Summary ===")
    print(f"total_documents: {report['total_documents']}")
    print(f"document_success_rate: {report['document_success_rate']:.2%}")
    print(f"average_retries_per_success: {report['average_retries_per_success']:.3f}")
    print(f"latency_p50_ms: {report['latency_p50_ms']:.1f}")
    print(f"latency_p95_ms: {report['latency_p95_ms']:.1f}")
    print(f"report_json_path: {report['report_json_path']}")
    print(f"report_md_path: {report['report_md_path']}")


if __name__ == "__main__":
    main()
