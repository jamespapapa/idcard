import { FailureReason, LocalQualityCheck } from "./types";

const THRESHOLDS = {
  blurMin: 120,
  glareMax: 0.08,
  brightnessMin: 70,
  brightnessMax: 230,
  cardEdgeRatioMin: 0.08,
};

function toGray(data: Uint8ClampedArray): number[] {
  const gray: number[] = [];
  for (let i = 0; i < data.length; i += 4) {
    gray.push(0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]);
  }
  return gray;
}

function variance(values: number[]): number {
  if (!values.length) return 0;
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  return values.reduce((acc, v) => acc + (v - avg) ** 2, 0) / values.length;
}

function laplacianVariance(gray: number[], width: number, height: number): number {
  const vals: number[] = [];
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const idx = y * width + x;
      const lap =
        gray[idx - width] +
        gray[idx - 1] +
        gray[idx + 1] +
        gray[idx + width] -
        4 * gray[idx];
      vals.push(lap);
    }
  }
  return variance(vals);
}

function percentile(sortedValues: number[], p: number): number {
  if (!sortedValues.length) return 0;
  const idx = Math.min(sortedValues.length - 1, Math.max(0, Math.floor((sortedValues.length - 1) * p)));
  return sortedValues[idx];
}

function estimateEdgeRatio(gray: number[], width: number, height: number): number {
  const strong: { x: number; y: number }[] = [];
  const gradThreshold = 30;

  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const idx = y * width + x;
      const gx = gray[idx + 1] - gray[idx - 1];
      const gy = gray[idx + width] - gray[idx - width];
      const mag = Math.sqrt(gx * gx + gy * gy);
      if (mag > gradThreshold) strong.push({ x, y });
    }
  }

  if (strong.length < 120) return 0;

  const xs = strong.map((p) => p.x).sort((a, b) => a - b);
  const ys = strong.map((p) => p.y).sort((a, b) => a - b);

  const minX = percentile(xs, 0.05);
  const maxX = percentile(xs, 0.95);
  const minY = percentile(ys, 0.05);
  const maxY = percentile(ys, 0.95);

  const boxWidth = maxX - minX + 1;
  const boxHeight = maxY - minY + 1;
  if (boxWidth <= 0 || boxHeight <= 0) return 0;

  const aspect = boxWidth / Math.max(1, boxHeight);
  if (aspect < 1.1 || aspect > 2.4) return 0;

  const boxArea = boxWidth * boxHeight;
  const coverage = boxArea / (width * height);
  const edgeDensity = strong.length / Math.max(boxArea, 1);

  if (edgeDensity < 0.012) return 0;
  return coverage;
}


function estimateLumaBoxRatio(gray: number[], width: number, height: number): number {
  const mean = gray.reduce((a, b) => a + b, 0) / gray.length;
  const pts: { x: number; y: number }[] = [];

  const threshold = mean + 12;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const v = gray[y * width + x];
      if (v >= threshold) pts.push({ x, y });
    }
  }

  if (pts.length < width * height * 0.03) return 0;

  const xs = pts.map((p) => p.x).sort((a, b) => a - b);
  const ys = pts.map((p) => p.y).sort((a, b) => a - b);

  const minX = percentile(xs, 0.03);
  const maxX = percentile(xs, 0.97);
  const minY = percentile(ys, 0.03);
  const maxY = percentile(ys, 0.97);

  const boxWidth = maxX - minX + 1;
  const boxHeight = maxY - minY + 1;
  if (boxWidth <= 0 || boxHeight <= 0) return 0;

  const aspect = boxWidth / Math.max(1, boxHeight);
  if (aspect < 1.1 || aspect > 2.5) return 0;

  const boxArea = boxWidth * boxHeight;
  const fill = pts.length / Math.max(boxArea, 1);
  if (fill < 0.25) return 0;

  return boxArea / (width * height);
}

export function runLocalQualityCheck(imageData: ImageData): LocalQualityCheck {
  const gray = toGray(imageData.data);
  const brightness = gray.reduce((a, b) => a + b, 0) / gray.length;
  const blurVariance = laplacianVariance(gray, imageData.width, imageData.height);

  const glarePixels = gray.filter((v) => v > 245).length;
  const glareRatio = glarePixels / gray.length;

  const cardEdgeRatio = Math.max(
    estimateEdgeRatio(gray, imageData.width, imageData.height),
    estimateLumaBoxRatio(gray, imageData.width, imageData.height)
  );

  const reasons: FailureReason[] = [];
  if (blurVariance < THRESHOLDS.blurMin) reasons.push("BLUR");
  if (glareRatio > THRESHOLDS.glareMax) reasons.push("GLARE");
  if (brightness < THRESHOLDS.brightnessMin) reasons.push("LOW_LIGHT");
  if (brightness > THRESHOLDS.brightnessMax) reasons.push("TOO_BRIGHT");
  if (cardEdgeRatio < THRESHOLDS.cardEdgeRatioMin) reasons.push("CROP_FAIL");

  return {
    pass: reasons.length === 0,
    reasons,
    scores: {
      blurVariance,
      glareRatio,
      brightness,
      cardEdgeRatio,
    },
  };
}

export const reasonMessageMap: Record<FailureReason, string> = {
  BLUR: "사진이 흔들렸어요. 손을 고정하고 다시 촬영해 주세요.",
  GLARE: "빛 반사가 강합니다. 조명을 피해서 다시 촬영해 주세요.",
  CROP_FAIL: "신분증 경계가 잘 보이지 않아요. 프레임에 맞춰 주세요.",
  LOW_LIGHT: "너무 어두워요. 밝은 곳에서 촬영해 주세요.",
  TOO_BRIGHT: "너무 밝아요. 빛을 줄이고 다시 촬영해 주세요.",
  OCR_PARSE_FAIL: "문자 추출에 실패했습니다. 다시 촬영해 주세요.",
  LOW_CONFIDENCE: "인식 신뢰도가 낮아요. 더 선명하게 촬영해 주세요.",
  FORMAT_INVALID: "필드 형식이 올바르지 않습니다. 다시 확인해 주세요.",
};
