# Korean ID OCR PoC 계획서

## 1) 아키텍처

## 구성요소

- **Frontend (Next.js + TS + Tailwind)**
  - 모바일 카메라 캡처
  - 클라이언트 사전 품질체크(Blur/Glare/밝기/경계)
  - 품질 실패 시 제출 차단 + 재시도 사유 코드 표시
  - OCR Provider/Engine 선택 드롭다운 (엔진 A/B 수동 비교)
  - OCR 결과/신뢰도/JSON 표시 + 마스킹 옵션
- **Backend (FastAPI + OpenCV + OCR Provider)**
  - 품질체크 재검증
  - 전처리 파이프라인 (원근보정, CLAHE, 샤프닝, 이진화)
  - OCR Provider interface 기반 추출
  - 후처리(정규식/포맷검증/오인식 교정)
  - 정책판단(PASS/REVIEW/RETRY)
- **Storage (SQLite + filesystem)**
  - 감사 로그(민감원문 미저장)
  - 선택적 원본 저장 + TTL 삭제
  - 평가 리포트(JSON/Markdown)

## 데이터 플로우

1. 모바일 촬영 → 로컬 품질체크
2. 실패 시 업로드 차단 (재시도 코드: BLUR/GLARE/CROP_FAIL/LOW_LIGHT)
3. 통과 이미지 업로드
4. 서버 품질 재검증 + 전처리
5. OCR provider 실행
6. 필드 파싱/검증/정규화
7. 정책 결정(PASS/REVIEW/RETRY)
8. 결과 + 신뢰도 + 실패 코드 반환
9. 감사로그 저장

## 확장성 포인트

- `OcrProvider` 인터페이스로 벤더 교체 최소화
- `factory.py`에서 provider 선택
- 정책 임계값 `.env` 외부화
- 평가 하네스 재사용으로 벤더별 성능 비교 가능

---

## 2) 임계값(Threshold) 튜닝 가이드

## 초기값(권장 시작점)

- `QUALITY_BLUR_MIN=120`
- `QUALITY_GLARE_RATIO_MAX=0.08`
- `BRIGHTNESS_LOW_MIN=70`
- `BRIGHTNESS_HIGH_MAX=230`
- `CARD_EDGE_MIN_AREA_RATIO=0.08`
- `PASS_CONFIDENCE_THRESHOLD=0.85`
- `REVIEW_CONFIDENCE_THRESHOLD=0.65`

## 튜닝 절차

1. 합성 + 실험 샘플로 `/api/v1/eval/run` 실행
2. 실패 유형 분포 확인 (`confusion_by_failure_type`)
3. 과도한 RETRY면 품질 문턱 완화, 오인식 증가면 강화
4. 필드별 exact-match 저하 필드 기준으로 OCR/후처리 규칙 강화
5. 목표 KPI 충족 시 기준값 고정 및 버전 태깅

## 추천 KPI

- 문서 성공률 ≥ 90%
- 필드 exact-match(핵심 필드) ≥ 95%
- p95 latency ≤ 1500ms
- 평균 재시도 ≤ 0.4

---

## 3) 웹 캡처 vs 네이티브 캡처 품질 비교 방법

## 측정 설계

- 동일 사용자군, 동일 조명 조건, 동일 단말군
- web/native 각각 동일 문서 세트 촬영
- 랜덤 교차 순서로 촬영(순서효과 방지)

## 수집 지표

- 품질 지표: blur variance, glare ratio, edge detect success
- OCR 지표: 문서 성공률, 필드 exact-match
- UX 지표: 재시도 횟수, 캡처 완료 시간

## 비교 방법

- 1차: 평균/중앙값 비교
- 2차: 비율 지표는 두 비율 검정, 지연시간은 비모수 검정(예: Mann-Whitney)
- 3차: 단말/조명/문서 타입을 공변량으로 층화 분석

## 의사결정 예시

- native가 web 대비 exact-match +3%p 이상 & p95 latency -15% 이상 개선 시 native 우선
- web이 유사 성능(+/-1%p) 달성 시 배포/운영비 관점에서 web 우선
