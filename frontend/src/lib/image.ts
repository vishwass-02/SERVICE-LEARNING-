// Client-side photo checks (SRS FR-8) and compression (FR-9). No dependencies.

export type QualityIssue = "too_dark" | "too_bright" | "too_blurry" | "too_small";

export interface PreparedImage {
  blob: Blob;          // JPEG, long edge <= MAX_EDGE
  dataUrl: string;     // small thumbnail for lists / offline history
  width: number;
  height: number;
  metrics: { brightness: number; sharpness: number };
  issue: QualityIssue | null;
}

const MAX_EDGE = 1024;
const THUMB_EDGE = 240;
const MIN_EDGE = 224;          // model input size — anything smaller is useless
// Thresholds are starting points; tune them on real field photos in Phase 5.
const DARK_LIMIT = 45;         // mean luma 0..255
const BRIGHT_LIMIT = 225;
const BLUR_LIMIT = 60;         // variance of Laplacian on a 256px grey copy

function loadImage(file: Blob): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("decode_failed")); };
    img.src = url;
  });
}

function draw(img: HTMLImageElement, maxEdge: number) {
  const scale = Math.min(1, maxEdge / Math.max(img.naturalWidth, img.naturalHeight));
  const w = Math.round(img.naturalWidth * scale);
  const h = Math.round(img.naturalHeight * scale);
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0, w, h);
  return { canvas, ctx, w, h };
}

/** Mean brightness and Laplacian variance (higher = sharper). */
export function measure(data: Uint8ClampedArray, w: number, h: number) {
  const grey = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    const y = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
    grey[p] = y; sum += y;
  }
  const brightness = sum / (w * h);
  let n = 0, mean = 0, m2 = 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      const lap = grey[i - w] + grey[i + w] + grey[i - 1] + grey[i + 1] - 4 * grey[i];
      n++; const d = lap - mean; mean += d / n; m2 += d * (lap - mean);
    }
  }
  return { brightness, sharpness: n > 1 ? m2 / (n - 1) : 0 };
}

export async function prepareImage(file: Blob): Promise<PreparedImage> {
  const img = await loadImage(file);
  const { canvas, w, h } = draw(img, MAX_EDGE);
  const probe = draw(img, 256);
  const metrics = measure(probe.ctx.getImageData(0, 0, probe.w, probe.h).data, probe.w, probe.h);

  let issue: QualityIssue | null = null;
  if (Math.min(img.naturalWidth, img.naturalHeight) < MIN_EDGE) issue = "too_small";
  else if (metrics.brightness < DARK_LIMIT) issue = "too_dark";
  else if (metrics.brightness > BRIGHT_LIMIT) issue = "too_bright";
  else if (metrics.sharpness < BLUR_LIMIT) issue = "too_blurry";

  const blob: Blob = await new Promise((res, rej) =>
    canvas.toBlob((b) => (b ? res(b) : rej(new Error("encode_failed"))), "image/jpeg", 0.85));
  const thumb = draw(img, THUMB_EDGE);
  const dataUrl = thumb.canvas.toDataURL("image/jpeg", 0.7);
  return { blob, dataUrl, width: w, height: h, metrics, issue };
}
