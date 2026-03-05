from app.services.ocr.base import OcrToken
from app.services.postprocess import normalize_date_string, normalize_rrn_or_dob, parse_fields


def test_date_normalization() -> None:
    assert normalize_date_string("2024.05.18") == "2024-05-18"
    assert normalize_date_string("20240518") == "2024-05-18"
    assert normalize_date_string("2024-13-18") == ""


def test_rrn_normalization_with_confusion_chars() -> None:
    assert normalize_rrn_or_dob("90O1O1-1I34567") == "900101-1134567"


def test_parse_fields_minimum() -> None:
    raw = "성명: 가온빛 주민등록번호: 900101-1234567 발급일자: 2024.05.12 발급기관: 한빛시청장"
    tokens = [
        OcrToken(text="가온빛", confidence=0.9, bbox=[1, 1, 10, 10]),
        OcrToken(text="900101-1234567", confidence=0.95, bbox=[2, 2, 10, 10]),
        OcrToken(text="2024.05.12", confidence=0.91, bbox=[3, 3, 10, 10]),
        OcrToken(text="한빛시청장", confidence=0.88, bbox=[4, 4, 10, 10]),
    ]
    fields = parse_fields(raw, tokens)

    assert fields["name"].text == "가온빛"
    assert fields["rrn_or_dob"].text == "900101-1234567"
    assert fields["issue_date"].text == "2024-05-12"
    assert fields["issuer"].text == "한빛시청장"
