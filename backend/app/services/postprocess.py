from __future__ import annotations

import re
from datetime import datetime
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Tuple

from app.schemas import BBox, FieldOutput
from app.services.ocr.base import OcrToken

FIELD_KEYS = ["name", "rrn_or_dob", "issue_date", "issuer"]
STOP_WORDS = {
    "성명",
    "이름",
    "발급기관",
    "발급일자",
    "주민등록번호",
    "면허증",
    "자동차운전면허증",
    "대한민국",
    "경기도",
    "서울특별시",
    "부산광역시",
    "수원시",
    "영통구",
    "영통로",
    "영통동",
    "황골마을",
    "주공",
    "마을",
}

COMMON_SURNAMES = {
    "김", "이", "박", "최", "정", "강", "조", "윤", "장", "임", "한", "오", "서", "신", "권", "황", "안", "송", "류", "전", "홍", "고", "문", "양", "손", "배", "백", "허", "유", "남", "심", "노", "하", "곽", "성", "차", "주", "우", "구", "민", "진", "지", "엄", "채", "원", "천", "방", "공", "현", "함", "변", "염", "여", "추", "도", "소", "석", "선", "설", "마", "길", "연", "위", "표", "명", "기", "반", "왕", "금", "옥", "육", "인", "맹", "제", "모", "남궁", "황보", "제갈", "선우", "사공", "독고", "망절"
}

ISSUER_CANDIDATES = [
    "경기남부지방경찰청",
    "경기북부지방경찰청",
    "서울지방경찰청",
    "부산지방경찰청",
    "인천지방경찰청",
    "대구지방경찰청",
    "광주지방경찰청",
    "대전지방경찰청",
    "울산지방경찰청",
]


def apply_confusion_corrections(value: str, field: str) -> str:
    value = value.strip()
    if field in {"rrn_or_dob", "issue_date"}:
        table = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8"})
        value = value.translate(table)
    return value


def normalize_date_string(raw: str) -> str:
    cleaned = re.sub(r"[^0-9]", "", raw)
    if len(cleaned) != 8:
        return ""

    try:
        dt = datetime.strptime(cleaned, "%Y%m%d")
    except ValueError:
        return ""
    return dt.strftime("%Y-%m-%d")


def normalize_rrn_or_dob(raw: str) -> str:
    candidate = apply_confusion_corrections(raw, "rrn_or_dob")
    candidate = re.sub(r"\s+", "", candidate)
    digits = re.sub(r"[^0-9]", "", candidate)

    if len(digits) >= 13:
        return f"{digits[:6]}-{digits[6:13]}"
    if len(digits) == 8:
        return normalize_date_string(digits)
    return ""


def _combine_text(raw_text: str) -> str:
    text = raw_text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _field_confidence(field_text: str, tokens: Iterable[OcrToken]) -> Tuple[float, List[BBox]]:
    if not field_text:
        return 0.0, []

    matched = []
    normalized_field = re.sub(r"[^0-9A-Za-z가-힣]", "", field_text)
    for token in tokens:
        token_norm = re.sub(r"[^0-9A-Za-z가-힣]", "", token.text)
        if token_norm and (token_norm in normalized_field or normalized_field in token_norm):
            matched.append(token)

    if not matched:
        return 0.0, []

    conf = sum(t.confidence for t in matched) / len(matched)
    bboxes = [BBox(x=t.bbox[0], y=t.bbox[1], w=t.bbox[2], h=t.bbox[3]) for t in matched]
    return float(conf), bboxes






def _group_tokens_by_line(tokens: List[OcrToken]) -> List[List[OcrToken]]:
    if not tokens:
        return []

    ordered = sorted(tokens, key=lambda t: (t.bbox[1], t.bbox[0]))
    lines: List[List[OcrToken]] = []

    for token in ordered:
        cy = token.bbox[1] + token.bbox[3] / 2
        placed = False
        for line in lines:
            line_cy = sum(t.bbox[1] + t.bbox[3] / 2 for t in line) / len(line)
            line_h = max(t.bbox[3] for t in line)
            if abs(cy - line_cy) <= max(12.0, line_h * 0.8):
                line.append(token)
                line.sort(key=lambda t: t.bbox[0])
                placed = True
                break
        if not placed:
            lines.append([token])

    return lines


def _extract_rrn_from_tokens(tokens: List[OcrToken]) -> str:
    lines = _group_tokens_by_line(tokens)
    for line in lines:
        joined = "".join(apply_confusion_corrections(t.text, "rrn_or_dob") for t in line)
        for chunk in re.finditer(r"[0-9\-\._\s]{8,30}", joined):
            normalized = normalize_rrn_or_dob(chunk.group(0))
            if re.fullmatch(r"\d{6}-\d{7}", normalized) and _looks_like_rrn_front(normalized[:6]):
                return normalized
    return ""


def _extract_name_from_tokens(tokens: List[OcrToken], rrn_or_dob: str) -> str:
    lines = _group_tokens_by_line(tokens)

    # rrn이 있는 줄의 앞 토큰에서 이름 후보 탐색
    if rrn_or_dob and re.fullmatch(r"\d{6}-\d{7}", rrn_or_dob):
        target_digits = rrn_or_dob.replace("-", "")
        for line in lines:
            line_join = "".join(apply_confusion_corrections(t.text, "rrn_or_dob") for t in line)
            line_digits = re.sub(r"[^0-9]", "", line_join)
            if target_digits not in line_digits:
                continue

            korean = "".join(re.findall(r"[가-힣]", "".join(t.text for t in line)))
            # rrn 줄에는 주소가 섞이는 경우가 있어 길이 제한
            for k in range(2, 6):
                m = re.search(rf"([가-힣]{{{k}}})$", korean)
                if m:
                    cand = m.group(1)
                    if _is_plausible_name(cand):
                        return cand

    # 일반 라인에서 2~4자 한국어 연속 단어
    for line in lines:
        korean_words = re.findall(r"[가-힣]{2,5}", " ".join(t.text for t in line))
        for word in korean_words:
            if _is_plausible_name(word):
                return word

    return ""


def _extract_issuer_from_tokens(tokens: List[OcrToken]) -> str:
    lines = _group_tokens_by_line(tokens)
    text = "\n".join(" ".join(t.text for t in line) for line in lines)
    return _extract_issuer(text)

def _find_driver_license_number(text: str) -> str:
    m = re.search(r"\d{2}\s*[-.]\s*\d{2}\s*[-.]\s*\d{6}\s*[-.]\s*\d{2}", text)
    return m.group(0) if m else ""

def _looks_like_rrn_front(front6: str) -> bool:
    if len(front6) != 6 or not front6.isdigit():
        return False

    mm = int(front6[2:4])
    dd = int(front6[4:6])
    return 1 <= mm <= 12 and 1 <= dd <= 31


def _extract_rrn_or_dob(text: str) -> str:
    # 1) 명시적 라벨 우선
    labeled = re.search(r"(?:주민등록번호|등록번호)\s*[:：]?\s*([0-9OIlSB\-\.—–_\s]{10,24})", text)
    if labeled:
        normalized = normalize_rrn_or_dob(labeled.group(1))
        if normalized:
            return normalized

    # 2) 운전면허 번호 주변 우선 탐색
    license_no = _find_driver_license_number(text)
    if license_no:
        idx = text.find(license_no)
        window = text[idx : idx + 160] if idx >= 0 else text
        for chunk in re.finditer(r"[0-9OIlSB\-\.—–_\s]{10,30}", window):
            normalized = normalize_rrn_or_dob(chunk.group(0))
            if re.fullmatch(r"\d{6}-\d{7}", normalized) and _looks_like_rrn_front(normalized[:6]):
                return normalized

    # 3) 본문 전체에서 13자리 주민번호 패턴 강건 추출
    for chunk in re.finditer(r"[0-9OIlSB\-\.—–_\s]{10,30}", text):
        normalized = normalize_rrn_or_dob(chunk.group(0))
        if re.fullmatch(r"\d{6}-\d{7}", normalized) and _looks_like_rrn_front(normalized[:6]):
            return normalized

    # 4) 생년월일 패턴
    for pattern in [r"((?:19|20)\d{2}[\./-]\d{2}[\./-]\d{2})", r"\b((?:19|20)\d{6})\b"]:
        m = re.search(pattern, text)
        if m:
            normalized = normalize_date_string(m.group(1))
            if normalized:
                return normalized

    return ""




def _is_plausible_name(name: str) -> bool:
    if not re.fullmatch(r"[가-힣]{2,5}", name):
        return False
    if name in STOP_WORDS:
        return False

    blocked_parts = ["주민", "등록", "발급", "기관", "운전", "면허", "경찰", "지방", "시청", "구청", "보통"]
    if any(part in name for part in blocked_parts):
        return False

    # 복성 우선 체크
    if len(name) >= 3 and name[:2] in COMMON_SURNAMES:
        return True

    # 단성 + 이름 패턴
    return name[:1] in COMMON_SURNAMES

def _extract_name(text: str, rrn_or_dob: str) -> str:
    patterns = [
        r"(?:성명|이름)\s*[:：]?\s*([가-힣]{2,5})",
        r"([가-힣]{2,5})\s*(?:주민등록번호|등록번호)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            candidate = m.group(1).strip()
            if _is_plausible_name(candidate):
                return candidate

    # 운전면허 번호 바로 뒤 이름 패턴 보강
    license_no = _find_driver_license_number(text)
    if license_no:
        idx = text.find(license_no)
        if idx >= 0:
            post = text[idx + len(license_no) : idx + len(license_no) + 80]
            names = re.findall(r"[가-힣]{2,5}", post)
            for n in names:
                if _is_plausible_name(n):
                    return n

    # rrn 앞에 오는 이름 패턴 보강
    if rrn_or_dob and re.fullmatch(r"\d{6}-\d{7}", rrn_or_dob):
        idx = text.find(rrn_or_dob)
        if idx > 0:
            pre = text[max(0, idx - 50) : idx]
            names = re.findall(r"[가-힣]{2,5}", pre)
            for n in reversed(names):
                if _is_plausible_name(n):
                    return n

    fallback = re.findall(r"\b[가-힣]{2,5}\b", text)
    for token in fallback:
        if token not in STOP_WORDS:
            return token
    return ""


def _extract_issue_date(text: str) -> str:
    labeled = re.search(r"(?:발급일자|발급일)\s*[:：]?\s*([0-9OIlSB\./-]{8,12})", text)
    if labeled:
        normalized = normalize_date_string(apply_confusion_corrections(labeled.group(1), "issue_date"))
        if normalized:
            return normalized

    date_candidates = re.findall(r"(?:19|20)\d{2}[\./-]\d{2}[\./-]\d{2}", text)
    normalized = [normalize_date_string(apply_confusion_corrections(d, "issue_date")) for d in date_candidates]
    normalized = [d for d in normalized if d]
    if not normalized:
        return ""

    # 무라벨 문서는 발급일을 가장 이른 날짜로 가정 (운전면허 형식 대응)
    return min(normalized)


def _normalize_issuer_noise(text: str) -> str:
    value = re.sub(r"\s+", "", text)
    replacements = {
        "경출": "경찰",
        "경철": "경찰",
        "경쳘": "경찰",
        "경좋": "경찰",
        "좋": "찰",
        "챙": "청",
        "창": "청",
        "청정": "청장",
        "청점": "청장",
        "지망": "지방",
        "치방": "지방",
    }
    for src, dst in replacements.items():
        value = value.replace(src, dst)
    return value


def _extract_issuer(text: str) -> str:
    noisy = _normalize_issuer_noise(text)

    patterns = [
        r"((?:[가-힣]{2,})?(?:지방)?경찰청(?:장)?)",
        r"([가-힣]{2,30}(?:청장|시장|군수|구청장|구청))",
    ]
    for pattern in patterns:
        m = re.search(pattern, noisy)
        if m:
            candidate = m.group(1)
            candidate = candidate.replace(" ", "")
            if candidate.endswith("경찰청"):
                return candidate
            return candidate

    # fuzzy fallback
    best = ""
    best_ratio = 0.0
    for c in ISSUER_CANDIDATES:
        ratio = SequenceMatcher(None, noisy, c).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best = c

    return best if best_ratio >= 0.45 else ""


def _is_name_valid(name: str) -> bool:
    return _is_plausible_name(name)


def _is_rrn_or_dob_valid(value: str) -> bool:
    if re.fullmatch(r"\d{6}-\d{7}", value):
        return True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return True
    return False


def _is_date_valid(value: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _is_issuer_valid(value: str) -> bool:
    return bool(re.search(r"(경찰청|청장|시장|군수|구청장|구청)$", value))


def parse_fields(raw_text: str, tokens: List[OcrToken]) -> Dict[str, FieldOutput]:
    combined = _combine_text(raw_text)

    rrn_from_tokens = _extract_rrn_from_tokens(tokens)
    normalized_rrn_or_dob = rrn_from_tokens or _extract_rrn_or_dob(combined)

    normalized_name = _extract_name(combined, normalized_rrn_or_dob).strip()
    if not normalized_name:
        normalized_name = _extract_name_from_tokens(tokens, normalized_rrn_or_dob).strip()

    normalized_issue_date = _extract_issue_date(combined)

    normalized_issuer = _extract_issuer(combined)
    if not normalized_issuer:
        normalized_issuer = _extract_issuer_from_tokens(tokens)

    values = {
        "name": normalized_name,
        "rrn_or_dob": normalized_rrn_or_dob,
        "issue_date": normalized_issue_date,
        "issuer": normalized_issuer,
    }

    validators = {
        "name": _is_name_valid,
        "rrn_or_dob": _is_rrn_or_dob_valid,
        "issue_date": _is_date_valid,
        "issuer": _is_issuer_valid,
    }

    results: Dict[str, FieldOutput] = {}
    for key in FIELD_KEYS:
        value = values.get(key, "")
        confidence, bboxes = _field_confidence(value, tokens)
        valid_format = validators[key](value)
        results[key] = FieldOutput(text=value, confidence=confidence, bboxes=bboxes, valid_format=valid_format)

    return results


def mask_sensitive_value(field_key: str, value: str) -> str:
    if not value:
        return value

    if field_key == "rrn_or_dob":
        if re.fullmatch(r"\d{6}-\d{7}", value):
            return f"{value[:8]}******"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return f"{value[:7]}**"
    if field_key == "name" and len(value) >= 2:
        return value[0] + "*" * (len(value) - 1)
    return value
