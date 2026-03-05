from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.config import Settings


@dataclass
class SyntheticRecord:
    image_path: str
    label_path: str
    doc_id: str
    attempt: int


FAMILY_NAMES = ["가", "나", "다", "라", "마", "사", "아", "자", "차", "카", "타", "파", "하"]
GIVEN_SYLLABLES = ["온", "유", "린", "빛", "솔", "새", "한", "결", "하", "늘", "지", "안", "도", "윤", "림"]
ISSUERS = ["한빛시청장", "가온구청장", "누리군수", "새봄시장", "온누리구청장"]


def _random_name(rng: random.Random) -> str:
    return rng.choice(FAMILY_NAMES) + rng.choice(GIVEN_SYLLABLES) + rng.choice(GIVEN_SYLLABLES)


def _random_rrn(rng: random.Random) -> str:
    yy = rng.randint(70, 10_0) % 100
    mm = rng.randint(1, 12)
    dd = rng.randint(1, 28)
    front = f"{yy:02d}{mm:02d}{dd:02d}"
    back = f"{rng.randint(1,4)}{rng.randint(0, 999999):06d}"
    return f"{front}-{back}"


def _random_issue_date(rng: random.Random) -> str:
    start = date(2015, 1, 1)
    offset = rng.randint(0, 3650)
    return (start + timedelta(days=offset)).strftime("%Y-%m-%d")


def _get_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ]
    for path in candidates:
        p = Path(path)
        if p.exists():
            return ImageFont.truetype(str(p), size=size)
    return ImageFont.load_default()


def _render_base_card(fields: Dict[str, str]) -> np.ndarray:
    width, height = 960, 620
    canvas = Image.new("RGB", (width, height), color=(206, 214, 226))
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle((30, 30, width - 30, height - 30), radius=18, outline=(65, 75, 95), width=4, fill=(232, 237, 246))

    title_font = _get_font(40)
    body_font = _get_font(34)
    value_font = _get_font(36)

    draw.text((60, 55), "대한민국 신분증(합성 데이터)", font=title_font, fill=(25, 30, 38))

    y = 160
    gap = 95
    entries = [
        ("성명", fields["name"]),
        ("주민등록번호", fields["rrn_or_dob"]),
        ("발급일자", fields["issue_date"].replace("-", ".")),
        ("발급기관", fields["issuer"]),
    ]

    for label, value in entries:
        draw.text((70, y), f"{label}", font=body_font, fill=(60, 66, 77))
        draw.text((310, y), ":", font=body_font, fill=(60, 66, 77))
        draw.text((350, y), value, font=value_font, fill=(10, 16, 26))
        y += gap

    np_img = np.array(canvas)
    return cv2.cvtColor(np_img, cv2.COLOR_RGB2BGR)


def _apply_variant(image: np.ndarray, variant: str, rng: random.Random) -> np.ndarray:
    out = image.copy()

    if variant == "blur":
        out = cv2.GaussianBlur(out, (9, 9), 2.2)
    elif variant == "glare":
        h, w = out.shape[:2]
        overlay = out.copy()
        center = (int(w * 0.7), int(h * 0.3))
        cv2.circle(overlay, center, int(min(h, w) * 0.18), (255, 255, 255), -1)
        out = cv2.addWeighted(overlay, 0.42, out, 0.58, 0)
    elif variant == "low_light":
        out = cv2.convertScaleAbs(out, alpha=0.55, beta=-25)
    elif variant == "too_bright":
        out = cv2.convertScaleAbs(out, alpha=1.2, beta=38)
    elif variant == "crop_fail":
        h, w = out.shape[:2]
        src = np.float32([[20, 20], [w - 20, 40], [w - 30, h - 20], [30, h - 30]])
        dst = np.float32([[120, 100], [w - 250, 10], [w - 70, h - 130], [170, h - 20]])
        m = cv2.getPerspectiveTransform(src, dst)
        out = cv2.warpPerspective(out, m, (w, h), borderValue=(20, 20, 20))

    noise = rng.normalvariate(0, 2.0)
    out = cv2.convertScaleAbs(out, alpha=1.0, beta=noise)
    return out


def generate_synthetic_dataset(
    *,
    settings: Settings,
    count: int,
    seed: int,
    output_dir: str | Path | None = None,
) -> List[SyntheticRecord]:
    rng = random.Random(seed)

    root = Path(output_dir) if output_dir else Path(settings.eval_dir) / "dataset"
    image_dir = root / "images"
    label_dir = root / "labels"
    image_dir.mkdir(parents=True, exist_ok=True)
    label_dir.mkdir(parents=True, exist_ok=True)

    records: List[SyntheticRecord] = []
    variants = ["blur", "glare", "low_light", "crop_fail", "too_bright"]

    for idx in range(count):
        doc_id = f"DOC-{idx:04d}"
        fields = {
            "name": _random_name(rng),
            "rrn_or_dob": _random_rrn(rng),
            "issue_date": _random_issue_date(rng),
            "issuer": rng.choice(ISSUERS),
        }

        base = _render_base_card(fields)

        attempts: List[Tuple[int, str]] = [(1, "clean")]
        if idx % 2 == 0:
            attempts.insert(0, (0, rng.choice(variants)))

        for attempt, variant in attempts:
            image = _apply_variant(base, variant, rng) if variant != "clean" else base.copy()
            image_name = f"{doc_id}_a{attempt}_{variant}.png"
            label_name = image_name.replace(".png", ".json")

            image_path = image_dir / image_name
            label_path = label_dir / label_name
            cv2.imwrite(str(image_path), image)

            label_payload = {
                "doc_id": doc_id,
                "attempt": attempt,
                "variant": variant,
                "expected_failure_hint": {
                    "blur": "BLUR",
                    "glare": "GLARE",
                    "low_light": "LOW_LIGHT",
                    "crop_fail": "CROP_FAIL",
                    "too_bright": "TOO_BRIGHT",
                    "clean": "",
                }[variant],
                "fields": fields,
            }
            label_path.write_text(json.dumps(label_payload, ensure_ascii=False, indent=2), encoding="utf-8")

            records.append(SyntheticRecord(image_path=str(image_path), label_path=str(label_path), doc_id=doc_id, attempt=attempt))

    return records
