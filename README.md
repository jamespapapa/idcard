# Korean ID OCR PoC (Quality-first)

모바일 웹에서 한국 신분증 이미지를 촬영/검사/전처리/OCR/평가까지 한 번에 수행하는 **production-style PoC**입니다.

> ⚠️ 본 프로젝트는 **합성(Synthetic) 데이터 기반 PoC**입니다. 실제 개인식별정보(PII) 하드코딩/샘플 포함 금지 원칙을 따릅니다.

## 왜 백엔드를 FastAPI로 선택했나?

이번 PoC는 OpenCV + OCR(Tesseract/EasyOCR) + 배치 평가 파이프라인이 핵심이라 Python 생태계가 가장 안정적입니다.

- OpenCV, Tesseract 래퍼, 데이터 전처리/평가 코드 구현이 빠름
- 추후 OCR 벤더 API adapter를 동일한 인터페이스로 쉽게 교체 가능
- FastAPI의 타입 기반 스키마/문서화로 FE-API 계약이 명확함

## 주요 기능

- 모바일 브라우저 카메라 캡처 + 프레임 가이드
- 실시간 품질 감지 + 자동 인식(품질 연속 통과 시 자동 전송, 수동 버튼은 fallback)
- 사전 품질 검사(blur/glare/밝기/경계 검출) 실패 시 제출 차단 + 한국어 액션 메시지
- OpenCV 전처리(원근 보정, CLAHE, denoise, sharpen, adaptive threshold)
- OCR Provider 추상화
  - `LocalBaselineProvider` (Tesseract/EasyOCR)
  - `MockVendorProvider` (외부 벤더 API 형태 시뮬레이션)
- 브라우저에서 Provider + Engine 선택 시도 가능
  - 예: `tesseract`, `tesseract_psm6`, `tesseract_psm11`, `easyocr(설치 시)`
- 필드 추출/정규화/검증
  - 이름, 주민등록번호(또는 생년월일), 발급일자, 발급기관
- 신뢰도 정책 PASS/REVIEW/RETRY (.env 임계값)
- SQLite 감사 로그(민감 원문 저장 없음)
- `/eval` 배치 평가 (문서 성공률, 필드 정확도, 재시도율, p50/p95 지연, 실패 혼동 리포트)
- 합성 데이터 생성기

## 프로젝트 구조

```text
.
├── backend
│   ├── app
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── schemas.py
│   │   ├── db.py
│   │   ├── models.py
│   │   ├── services
│   │   │   ├── pipeline.py
│   │   │   ├── quality.py
│   │   │   ├── preprocessing.py
│   │   │   ├── postprocess.py
│   │   │   ├── policy.py
│   │   │   ├── evaluation.py
│   │   │   ├── synthetic.py
│   │   │   ├── storage.py
│   │   │   ├── audit.py
│   │   │   └── ocr
│   │   │       ├── base.py
│   │   │       ├── local_baseline.py
│   │   │       ├── mock_vendor.py
│   │   │       └── factory.py
│   │   └── tools/eval_cli.py
│   ├── tests
│   ├── requirements.txt
│   └── Dockerfile
├── frontend
│   ├── app
│   ├── components
│   ├── lib
│   └── Dockerfile
├── docs
│   ├── poc-plan.md
│   └── ab-test-plan.md
├── docker-compose.yml
└── .env.example
```

## 빠른 시작 (One command)

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: http://localhost:3000
- Backend: http://localhost:8000
- Health: http://localhost:8000/health

## 로컬 테스트

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

## API 예시 (curl)

### 1) OCR 처리

```bash
curl -X POST "http://localhost:8000/api/v1/ocr/process" \
  -F "image=@./backend/data/eval/dataset/images/DOC-0001_a1_clean.png" \
  -F "provider=local_baseline" \
  -F "ocr_engine=tesseract_psm11" \
  -F "retry_count=0" \
  -F "mask_output=true"
```

### 1-1) OCR 엔진 목록 조회

```bash
curl "http://localhost:8000/api/v1/ocr/engines"
```

### 2) 합성 데이터 생성

```bash
curl -X POST "http://localhost:8000/api/v1/eval/generate" \
  -H "Content-Type: application/json" \
  -d '{"count":40,"seed":7}'
```

### 3) 배치 평가 실행

```bash
curl -X POST "http://localhost:8000/api/v1/eval/run" \
  -H "Content-Type: application/json" \
  -d '{}'
```

### 4) 로그 지표 요약

```bash
curl "http://localhost:8000/api/v1/metrics/summary"
```

## CLI 평가 툴

```bash
cd backend
python -m app.tools.eval_cli --generate --count 40 --seed 7 --provider local_baseline
```

리포트 출력:
- JSON: `backend/data/eval/reports/eval-report-*.json`
- Markdown: `backend/data/eval/reports/eval-report-*.md`

## 환경변수 핵심

- `QUALITY_BLUR_MIN`, `QUALITY_GLARE_RATIO_MAX`, `BRIGHTNESS_LOW_MIN`, `BRIGHTNESS_HIGH_MAX`
- `PASS_CONFIDENCE_THRESHOLD`, `REVIEW_CONFIDENCE_THRESHOLD`
- `STORE_RAW_IMAGES` (기본 false)
- `RAW_IMAGE_RETENTION_HOURS`
- `SAVE_DEBUG_IMAGES`

## 개인정보/보안 설계 (PoC)

- 기본: 민감값 마스킹 ON
- 기본: 원본 이미지 저장 OFF
- 저장 ON일 때도 TTL(`RAW_IMAGE_RETENTION_HOURS`) 이후 자동 삭제
- SQLite 감사 로그에는 **민감 원문 텍스트 저장 금지**

## Postman

`docs` 폴더의 curl 예시를 Postman Import > Raw text로 바로 가져와 실행할 수 있습니다.
