"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { fetchOcrEngineCatalog, uploadIdImage } from "@/lib/api";
import { reasonMessageMap, runLocalQualityCheck } from "@/lib/quality";
import { LocalQualityCheck, OcrEngineCatalog, OcrProviderOption, OcrResponse } from "@/lib/types";

const fieldLabelMap: Record<string, string> = {
  name: "이름",
  rrn_or_dob: "주민등록번호/생년월일",
  issue_date: "발급일자",
  issuer: "발급기관",
};

const GUIDE_WIDTH_RATIO = 0.86;
const GUIDE_HEIGHT_RATIO = 0.56;
const AUTO_SCAN_INTERVAL_MS = 650;
const AUTO_STABLE_REQUIRED = 2;

type FrameSnapshot = {
  blob: Blob;
  quality: LocalQualityCheck;
};

function decisionStyle(decision: string): string {
  if (decision === "PASS") return "bg-emerald-100 text-emerald-700";
  if (decision === "REVIEW") return "bg-amber-100 text-amber-700";
  return "bg-rose-100 text-rose-700";
}

function getGuideRect(width: number, height: number) {
  const w = Math.max(1, Math.floor(width * GUIDE_WIDTH_RATIO));
  const h = Math.max(1, Math.floor(height * GUIDE_HEIGHT_RATIO));
  const x = Math.max(0, Math.floor((width - w) / 2));
  const y = Math.max(0, Math.floor((height - h) / 2));
  return { x, y, w, h };
}

export default function CaptureClient() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const previewUrlRef = useRef<string>("");
  const scanBusyRef = useRef(false);
  const autoSubmittingRef = useRef(false);

  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [capturedBlob, setCapturedBlob] = useState<Blob | null>(null);
  const [localQuality, setLocalQuality] = useState<LocalQualityCheck | null>(null);
  const [result, setResult] = useState<OcrResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [provider, setProvider] = useState("local_baseline");
  const [engine, setEngine] = useState("tesseract");
  const [catalog, setCatalog] = useState<OcrEngineCatalog | null>(null);
  const [retryCount, setRetryCount] = useState(0);
  const [retryReason, setRetryReason] = useState("");
  const [passStreak, setPassStreak] = useState(0);
  const [autoMode, setAutoMode] = useState(true);
  const [maskOutput, setMaskOutput] = useState(
    (process.env.NEXT_PUBLIC_MASK_DEFAULT ?? "true").toLowerCase() !== "false"
  );

  const revokePreviewUrl = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = "";
    }
  }, []);

  const setPreviewFromBlob = useCallback(
    (blob: Blob) => {
      revokePreviewUrl();
      const url = URL.createObjectURL(blob);
      previewUrlRef.current = url;
      setPreviewUrl(url);
    },
    [revokePreviewUrl]
  );

  useEffect(() => {
    return () => {
      revokePreviewUrl();
    };
  }, [revokePreviewUrl]);

  useEffect(() => {
    let stream: MediaStream | null = null;

    const boot = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: 1920 },
            height: { ideal: 1080 },
          },
          audio: false,
        });
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
        }
      } catch {
        setError("카메라 접근에 실패했습니다. 브라우저 권한을 확인해 주세요.");
      }
    };

    boot();

    return () => {
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  useEffect(() => {
    const loadCatalog = async () => {
      try {
        const data = await fetchOcrEngineCatalog();
        setCatalog(data);
        setProvider(data.default_provider);
        setEngine(data.default_engine);
      } catch (err) {
        setError(err instanceof Error ? err.message : "OCR 엔진 목록 로드 실패");
      }
    };

    loadCatalog();
  }, []);

  const providerOptions = useMemo<OcrProviderOption[]>(() => {
    if (catalog) return catalog.providers;
    return [
      {
        value: "local_baseline",
        label: "Local Baseline",
        engines: [
          { value: "tesseract", label: "Tesseract (기본)", installed: true },
          { value: "tesseract_psm6", label: "Tesseract PSM6 (문단)", installed: true },
          { value: "tesseract_psm11", label: "Tesseract PSM11 (희소 텍스트)", installed: true },
        ],
      },
      {
        value: "mock_vendor",
        label: "Mock Vendor",
        engines: [{ value: "mock_default", label: "Mock Vendor Default", installed: true }],
      },
    ];
  }, [catalog]);

  const selectedProvider = useMemo<OcrProviderOption | null>(() => {
    return providerOptions.find((item) => item.value === provider) ?? null;
  }, [provider, providerOptions]);

  const selectedEngineMeta = useMemo(() => {
    return selectedProvider?.engines.find((item) => item.value === engine) ?? null;
  }, [selectedProvider, engine]);

  useEffect(() => {
    const installedEngine = selectedProvider?.engines.find((item) => item.installed)?.value;
    if (!selectedProvider) return;
    if (selectedProvider.engines.some((item) => item.value === engine && item.installed)) return;
    setEngine(installedEngine ?? selectedProvider.engines[0]?.value ?? "");
  }, [selectedProvider, engine]);

  const localQualityMessages = useMemo(() => {
    if (!localQuality || localQuality.pass) return [];
    return localQuality.reasons.map((reason) => reasonMessageMap[reason]);
  }, [localQuality]);

  const autoStatus = useMemo(() => {
    if (!autoMode) return "자동 감지 OFF";
    if (loading) return "OCR 처리 중...";
    if (result) return "인식 완료. 다시 스캔으로 재시작";
    if (!localQuality) return "카메라 준비 중";
    if (localQuality.pass) return `품질 통과 (${passStreak}/${AUTO_STABLE_REQUIRED}) 자동 인식 대기`;
    const first = localQuality.reasons[0];
    return first ? reasonMessageMap[first] : "프레임에 맞춰 주세요";
  }, [autoMode, loading, result, localQuality, passStreak]);

  const grabFrame = useCallback(async (): Promise<FrameSnapshot | null> => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas) return null;

    const width = video.videoWidth;
    const height = video.videoHeight;
    if (!width || !height) return null;

    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    ctx.drawImage(video, 0, 0, width, height);

    const guideRect = getGuideRect(width, height);
    const guideImageData = ctx.getImageData(guideRect.x, guideRect.y, guideRect.w, guideRect.h);
    const quality = runLocalQualityCheck(guideImageData);
    setLocalQuality(quality);

    const croppedCanvas = document.createElement("canvas");
    croppedCanvas.width = guideRect.w;
    croppedCanvas.height = guideRect.h;
    const croppedCtx = croppedCanvas.getContext("2d");
    if (!croppedCtx) return null;

    croppedCtx.drawImage(
      canvas,
      guideRect.x,
      guideRect.y,
      guideRect.w,
      guideRect.h,
      0,
      0,
      guideRect.w,
      guideRect.h
    );

    const blob = await new Promise<Blob | null>((resolve) => {
      croppedCanvas.toBlob((value) => resolve(value), "image/jpeg", 0.95);
    });

    if (!blob) return null;
    return { blob, quality };
  }, []);

  const submitBlob = useCallback(
    async (blob: Blob) => {
      setLoading(true);
      setError("");
      try {
        const response = await uploadIdImage({
          blob,
          provider,
          engine,
          retryCount,
          maskOutput,
        });
        setResult(response);

        if (response.decision === "RETRY") {
          setRetryReason(response.failure_reasons[0] ?? "OCR_PARSE_FAIL");
          setRetryCount((n) => n + 1);
        } else {
          setRetryReason("");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "알 수 없는 오류");
      } finally {
        setLoading(false);
      }
    },
    [provider, engine, retryCount, maskOutput]
  );

  const capture = useCallback(async () => {
    setError("");
    setResult(null);

    const frame = await grabFrame();
    if (!frame) {
      setError("카메라 프레임을 가져오지 못했습니다.");
      return;
    }

    if (!frame.quality.pass) {
      setCapturedBlob(null);
      revokePreviewUrl();
      setPreviewUrl("");
      const code = frame.quality.reasons[0] ?? "CROP_FAIL";
      setRetryReason(code);
      setRetryCount((n) => n + 1);
      setPassStreak(0);
      return;
    }

    setCapturedBlob(frame.blob);
    setPreviewFromBlob(frame.blob);
  }, [grabFrame, revokePreviewUrl, setPreviewFromBlob]);

  const submit = useCallback(async () => {
    if (!capturedBlob) {
      setError("먼저 품질 검사를 통과한 이미지를 촬영해 주세요.");
      return;
    }

    if (localQuality && !localQuality.pass) {
      setError("품질 조건을 만족하지 않아 전송할 수 없습니다.");
      return;
    }

    await submitBlob(capturedBlob);
  }, [capturedBlob, localQuality, submitBlob]);

  useEffect(() => {
    if (!autoMode) return;

    const timerId = window.setInterval(async () => {
      if (scanBusyRef.current || autoSubmittingRef.current) return;
      if (loading || result) return;

      scanBusyRef.current = true;
      try {
        const frame = await grabFrame();
        if (!frame) return;

        if (!frame.quality.pass) {
          setPassStreak(0);
          return;
        }

        setPassStreak((prev) => {
          const next = Math.min(prev + 1, AUTO_STABLE_REQUIRED);
          if (next < AUTO_STABLE_REQUIRED) return next;

          if (!autoSubmittingRef.current) {
            autoSubmittingRef.current = true;
            setCapturedBlob(frame.blob);
            setPreviewFromBlob(frame.blob);
            void submitBlob(frame.blob).finally(() => {
              autoSubmittingRef.current = false;
            });
          }
          return 0;
        });
      } finally {
        scanBusyRef.current = false;
      }
    }, AUTO_SCAN_INTERVAL_MS);

    return () => {
      window.clearInterval(timerId);
    };
  }, [autoMode, loading, result, grabFrame, setPreviewFromBlob, submitBlob]);

  const resetCapture = useCallback(() => {
    setCapturedBlob(null);
    revokePreviewUrl();
    setPreviewUrl("");
    setLocalQuality(null);
    setResult(null);
    setError("");
    setPassStreak(0);
    setRetryReason("");
  }, [revokePreviewUrl]);

  return (
    <main className="mx-auto min-h-screen w-full max-w-3xl p-4 pb-16">
      <h1 className="mb-2 text-2xl font-bold">한국 신분증 OCR PoC (모바일 웹)</h1>
      <p className="mb-4 text-sm text-slate-600">
        개인정보 보호 안내: 기본 설정은 민감정보 마스킹이며, 원본 이미지는 기본 저장하지 않습니다.
      </p>

      <section className="card mb-4">
        <div className="mb-2 flex items-center justify-between text-sm">
          <span className="font-medium">카메라 캡처</span>
          <span className="text-slate-500">프레임 안에 신분증을 맞추면 자동 인식됩니다</span>
        </div>

        <div className="relative overflow-hidden rounded-lg border border-slate-300 bg-black">
          <video ref={videoRef} className="h-[360px] w-full object-cover" playsInline muted />
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div
              className={`h-[56%] w-[86%] rounded-xl border-2 border-dashed ${
                localQuality?.pass ? "border-emerald-300 bg-emerald-500/10" : "border-amber-300 bg-amber-500/10"
              }`}
            />
          </div>
          <div className="absolute bottom-2 left-2 rounded bg-black/60 px-2 py-1 text-xs text-white">{autoStatus}</div>
        </div>
        <canvas ref={canvasRef} className="hidden" />

        <div className="mt-3 grid grid-cols-2 gap-2 text-sm md:flex md:items-center">
          <button
            type="button"
            onClick={() => setAutoMode((v) => !v)}
            className="rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white"
          >
            자동 감지 {autoMode ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={capture}
            className="rounded-lg bg-brand-500 px-4 py-2 font-semibold text-white hover:bg-brand-700"
          >
            수동 촬영
          </button>
          <button
            type="button"
            onClick={submit}
            disabled={loading || !capturedBlob}
            className="rounded-lg bg-slate-900 px-4 py-2 font-semibold text-white disabled:opacity-40"
          >
            {loading ? "처리 중..." : "수동 OCR 전송"}
          </button>
          <button type="button" onClick={resetCapture} className="rounded-lg border border-slate-300 px-4 py-2">
            다시 스캔
          </button>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={maskOutput} onChange={(e) => setMaskOutput(e.target.checked)} />
            민감정보 마스킹
          </label>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <label className="font-medium">OCR Provider</label>
          <select
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value);
              setPassStreak(0);
              setResult(null);
            }}
            className="rounded-md border border-slate-300 px-2 py-1"
          >
            {providerOptions.map((item) => (
              <option key={item.value} value={item.value}>
                {item.value} ({item.label})
              </option>
            ))}
          </select>

          <label className="ml-2 font-medium">Engine</label>
          <select
            value={engine}
            onChange={(e) => {
              setEngine(e.target.value);
              setPassStreak(0);
              setResult(null);
            }}
            className="rounded-md border border-slate-300 px-2 py-1"
          >
            {(selectedProvider?.engines ?? []).map((item) => (
              <option key={item.value} value={item.value} disabled={!item.installed}>
                {item.label}
                {!item.installed ? " (설치 필요)" : ""}
              </option>
            ))}
          </select>
        </div>
        {selectedEngineMeta?.note && <p className="mt-2 text-xs text-slate-500">{selectedEngineMeta.note}</p>}

        {previewUrl && (
          <div className="mt-4">
            <p className="mb-2 text-sm font-semibold">전송 이미지 (가이드 영역 자동 크롭)</p>
            <img src={previewUrl} alt="captured" className="max-h-64 rounded border border-slate-300" />
          </div>
        )}

        {localQuality && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
            <p className="font-semibold">실시간 품질 체크: {localQuality.pass ? "통과" : "정렬 필요"}</p>
            <ul className="mt-2 list-disc pl-4 text-slate-700">
              <li>Blur variance: {localQuality.scores.blurVariance.toFixed(1)}</li>
              <li>Glare ratio: {localQuality.scores.glareRatio.toFixed(3)}</li>
              <li>Brightness: {localQuality.scores.brightness.toFixed(1)}</li>
              <li>Edge ratio: {localQuality.scores.cardEdgeRatio.toFixed(3)}</li>
            </ul>
            {!localQuality.pass && (
              <ul className="mt-2 list-disc pl-4 text-rose-600">
                {localQualityMessages.map((msg) => (
                  <li key={msg}>{msg}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {retryReason && (
          <p className="mt-2 text-sm text-amber-700">
            재시도 코드: <strong>{retryReason}</strong> (누적 재시도: {retryCount})
          </p>
        )}
      </section>

      {error && <p className="mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}

      {result && (
        <section className="card">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-lg font-bold">OCR 결과</h2>
            <span className={`rounded px-2 py-1 text-xs font-semibold ${decisionStyle(result.decision)}`}>
              {result.decision}
            </span>
          </div>

          <div className="mb-3 grid gap-2 text-sm md:grid-cols-2">
            <p>Job ID: {result.job_id}</p>
            <p>Provider: {result.provider}</p>
            <p>Engine: {result.engine}</p>
            <p>Latency: {result.latency_ms.toFixed(1)}ms</p>
            <p>원본 저장: {result.raw_image_stored ? "예" : "아니오"}</p>
          </div>

          <div className="space-y-3">
            {Object.entries(result.fields).map(([key, value]) => (
              <div key={key} className="rounded border border-slate-200 p-3 text-sm">
                <p className="font-semibold">{fieldLabelMap[key] ?? key}</p>
                <p className="mt-1">값: {value.text || "(비어있음)"}</p>
                <p>신뢰도: {(value.confidence * 100).toFixed(1)}%</p>
                <p>형식 검증: {value.valid_format ? "정상" : "실패"}</p>
              </div>
            ))}
          </div>

          <div className="mt-4 text-sm">
            <p className="font-semibold">실패 사유 코드</p>
            {result.failure_reasons.length ? (
              <ul className="mt-1 list-disc pl-4 text-rose-700">
                {result.failure_reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-600">없음</p>
            )}
          </div>

          <details className="mt-4 rounded border border-slate-200 p-3 text-xs">
            <summary className="cursor-pointer font-semibold">구조화 JSON 보기</summary>
            <pre className="mt-2 overflow-x-auto whitespace-pre-wrap">{JSON.stringify(result, null, 2)}</pre>
          </details>
        </section>
      )}
    </main>
  );
}
