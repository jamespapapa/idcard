export type FailureReason =
  | "BLUR"
  | "GLARE"
  | "CROP_FAIL"
  | "LOW_LIGHT"
  | "TOO_BRIGHT"
  | "OCR_PARSE_FAIL"
  | "LOW_CONFIDENCE"
  | "FORMAT_INVALID";

export interface BBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface FieldOutput {
  text: string;
  confidence: number;
  bboxes: BBox[];
  valid_format: boolean;
}

export interface Quality {
  is_pass: boolean;
  reasons: FailureReason[];
  scores: {
    blur_variance: number;
    glare_ratio: number;
    brightness: number;
    edge_area_ratio: number;
  };
}

export interface OcrResponse {
  job_id: string;
  provider: string;
  engine: string;
  decision: "PASS" | "REVIEW" | "RETRY";
  quality: Quality;
  fields: Record<string, FieldOutput>;
  failure_reasons: FailureReason[];
  latency_ms: number;
  created_at: string;
  masked: boolean;
  raw_image_stored: boolean;
}

export interface LocalQualityCheck {
  pass: boolean;
  reasons: FailureReason[];
  scores: {
    blurVariance: number;
    glareRatio: number;
    brightness: number;
    cardEdgeRatio: number;
  };
}

export interface OcrEngineOption {
  value: string;
  label: string;
  installed: boolean;
  note?: string | null;
}

export interface OcrProviderOption {
  value: string;
  label: string;
  engines: OcrEngineOption[];
}

export interface OcrEngineCatalog {
  providers: OcrProviderOption[];
  default_provider: string;
  default_engine: string;
}
