# A/B 테스트 계획서: Web Capture vs Native Capture

## 1) 실험 목표

- 가설 H1: Native capture가 Web capture 대비 OCR 정확도와 재시도율에서 유의미하게 우수하다.
- 귀무가설 H0: 두 방식 간 성능 차이가 없다.

## 2) 실험군 정의

- **A군 (Control)**: 모바일 웹 캡처 (현재 PoC)
- **B군 (Treatment)**: 네이티브 앱 캡처

동일한 OCR backend/provider를 사용하여 캡처 레이어만 비교한다.

## 3) 주요 지표

- 1차 지표
  - 문서 성공률
  - 필드 exact-match 정확도 (이름, RRN/생년월일, 발급일자, 발급기관)
- 2차 지표
  - 평균 재시도 횟수
  - p50/p95 end-to-end latency
  - 실패 유형 분포(BLUR/GLARE/CROP_FAIL/OCR_PARSE_FAIL)

## 4) 표본 수 추정 방법

비율 차이 검정 기반(양측, α=0.05, power=0.8).

예시: baseline exact-match 90%, 최소 검출 효과(MDE) 3%p (0.90 → 0.93)

근사식:

\[
n \approx \frac{2 (Z_{1-\alpha/2} + Z_{power})^2 \bar{p}(1-\bar{p})}{\Delta^2}
\]

- \(\bar{p}=(p_1+p_2)/2\)
- \(\Delta = p_2 - p_1\)
- 실무에서는 여유분 10~15% 추가

권장: 군당 최소 1,000~1,500 문서 샘플(단말/조명 층화 포함)

## 5) 실험 운영

- 트래픽 분배: 50:50
- 기간: 최소 2주(요일/시간대 편향 방지)
- 층화: 기기 OS, 기기 모델, 조명 상태, 네트워크 상태
- 제외 기준: 업로드 실패/비정상 세션 로그

## 6) 판정 기준 (Acceptance Criteria)

다음을 모두 만족하면 B군(native) 승리:

1. 핵심 필드 exact-match 정확도 ≥ 목표치 (예: 96%)
2. A 대비 exact-match +2%p 이상 (p<0.05)
3. 평균 재시도 횟수 A 대비 15% 이상 감소
4. p95 latency 악화가 10% 이내

Web 유지 조건:

- 성능 차이가 통계적으로 미미(±1%p)하고
- 운영/배포 비용이 낮은 경우

## 7) 리스크 및 완화

- 단말 편향: OS/모델 균형 샘플링
- 환경 편향: 조명 가이드 + 메타데이터 기록
- 학습효과: 촬영 순서 랜덤화
- 개인정보 리스크: 민감 데이터 마스킹 + raw 저장 기본 OFF
