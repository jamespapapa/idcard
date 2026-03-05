import { OcrEngineCatalog, OcrResponse } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/backend";

export async function uploadIdImage(params: {
  blob: Blob;
  provider: string;
  engine: string;
  retryCount: number;
  maskOutput: boolean;
}): Promise<OcrResponse> {
  const formData = new FormData();
  formData.append("image", params.blob, "capture.jpg");
  formData.append("provider", params.provider);
  formData.append("ocr_engine", params.engine);
  formData.append("retry_count", String(params.retryCount));
  formData.append("mask_output", String(params.maskOutput));

  const res = await fetch(`${API_BASE}/api/v1/ocr/process`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const text = await res.text();
    throw new Error(`OCR 요청 실패 (${res.status}): ${text}`);
  }

  return (await res.json()) as OcrResponse;
}

export async function fetchOcrEngineCatalog(): Promise<OcrEngineCatalog> {
  const res = await fetch(`${API_BASE}/api/v1/ocr/engines`, { cache: "no-store" });
  if (!res.ok) {
    throw new Error("OCR 엔진 목록을 불러오지 못했습니다.");
  }
  return (await res.json()) as OcrEngineCatalog;
}

export async function runEval(): Promise<any> {
  const res = await fetch(`${API_BASE}/api/v1/eval/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (!res.ok) throw new Error("평가 실행 실패");
  return res.json();
}
