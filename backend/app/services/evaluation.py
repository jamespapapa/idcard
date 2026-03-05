from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session

from app.config import Settings
from app.services.pipeline import run_ocr_pipeline


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = int(round((len(values) - 1) * p))
    return float(values[k])


def _load_dataset(dataset_dir: Path) -> Dict[str, List[dict]]:
    label_dir = dataset_dir / "labels"
    docs: Dict[str, List[dict]] = defaultdict(list)

    for label_file in sorted(label_dir.glob("*.json")):
        payload = json.loads(label_file.read_text(encoding="utf-8"))
        image_name = label_file.name.replace(".json", ".png")
        payload["image_path"] = str(dataset_dir / "images" / image_name)
        docs[payload["doc_id"]].append(payload)

    for doc_id in docs:
        docs[doc_id] = sorted(docs[doc_id], key=lambda x: x.get("attempt", 0))

    return docs


def run_evaluation(
    *,
    settings: Settings,
    db: Session,
    dataset_dir: str | Path,
    provider: str | None = None,
) -> dict:
    dataset_root = Path(dataset_dir)
    docs = _load_dataset(dataset_root)

    total_docs = len(docs)
    successful_docs = 0
    retries_total = 0

    field_keys = settings.required_fields_list
    field_hit = Counter({k: 0 for k in field_keys})
    field_total = Counter({k: 0 for k in field_keys})

    latency_values: List[float] = []
    confusion = Counter()

    attempt_logs = []

    for doc_id, attempts in docs.items():
        success_result = None
        retries_before_success = 0
        ground_truth = attempts[-1]["fields"]

        for attempt in attempts:
            image_bytes = Path(attempt["image_path"]).read_bytes()
            response = run_ocr_pipeline(
                image_bytes=image_bytes,
                settings=settings,
                db=db,
                provider_name=provider,
                retry_count=attempt.get("attempt", 0),
                mask_output=False,
            )
            latency_values.append(response.latency_ms)
            attempt_logs.append(
                {
                    "doc_id": doc_id,
                    "attempt": attempt.get("attempt", 0),
                    "variant": attempt.get("variant", ""),
                    "decision": response.decision,
                    "failure_reasons": response.failure_reasons,
                    "latency_ms": response.latency_ms,
                }
            )

            if response.decision == "RETRY":
                retries_before_success += 1
                if response.failure_reasons:
                    for reason in response.failure_reasons:
                        confusion[reason] += 1
                continue

            success_result = response
            break

        if success_result is None:
            # 마지막 시도도 RETRY인 경우 실패 문서로 집계
            continue

        successful_docs += 1
        retries_total += retries_before_success

        for key in field_keys:
            expected = str(ground_truth.get(key, "")).strip()
            actual = str(success_result.fields.get(key).text if success_result.fields.get(key) else "").strip()
            field_total[key] += 1
            if expected == actual:
                field_hit[key] += 1
            else:
                confusion[f"FIELD_MISMATCH_{key}"] += 1

    success_rate = successful_docs / total_docs if total_docs else 0.0
    avg_retries = retries_total / successful_docs if successful_docs else 0.0
    field_accuracy = {
        key: (field_hit[key] / field_total[key] if field_total[key] else 0.0)
        for key in field_keys
    }

    report = {
        "generated_at": datetime.utcnow().isoformat(),
        "provider": provider or settings.ocr_provider,
        "total_documents": total_docs,
        "document_success_rate": success_rate,
        "field_exact_match_accuracy": field_accuracy,
        "average_retries_per_success": avg_retries,
        "latency_p50_ms": _percentile(latency_values, 0.50),
        "latency_p95_ms": _percentile(latency_values, 0.95),
        "confusion_by_failure_type": dict(confusion),
        "attempt_logs": attempt_logs,
    }

    reports_dir = Path(settings.eval_dir) / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    json_path = reports_dir / f"eval-report-{ts}.json"
    md_path = reports_dir / f"eval-report-{ts}.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# OCR 평가 리포트",
        "",
        f"- 생성시각: {report['generated_at']} UTC",
        f"- Provider: {report['provider']}",
        f"- 문서 성공률: {report['document_success_rate']:.2%}",
        f"- 평균 재시도(성공 문서 기준): {report['average_retries_per_success']:.3f}",
        f"- 지연시간 p50/p95(ms): {report['latency_p50_ms']:.1f} / {report['latency_p95_ms']:.1f}",
        "",
        "## 필드 정확도 (Exact Match)",
    ]
    for key, score in field_accuracy.items():
        md.append(f"- {key}: {score:.2%}")

    md.append("\n## 실패 유형 혼동 리포트")
    if confusion:
        for reason, count in sorted(confusion.items(), key=lambda x: x[1], reverse=True):
            md.append(f"- {reason}: {count}")
    else:
        md.append("- 없음")

    md_path.write_text("\n".join(md), encoding="utf-8")

    report["report_json_path"] = str(json_path)
    report["report_md_path"] = str(md_path)
    return report
