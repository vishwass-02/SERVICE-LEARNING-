/**
 * The server's classifier preprocessing (backend/app/inference/tflite_classifier.py:preprocess), ported so the phone
 * feeds the model the same numbers:
 *   1. resize so the short side is `storedShortSide` with Pillow's BICUBIC (only when shrinking)
 *   2. centre square crop
 *   3. bilinear resize to the model size with TensorFlow's maths (half-pixel centres, no antialias)
 *
 * Step 1 follows Pillow's C implementation (libImaging/Resample.c) exactly — fixed-point coefficients with 22
 * fractional bits, horizontal pass then vertical, rounding and clipping to 8 bits after each pass — so it gives
 * byte-identical output (backend/tests/test_ondevice_preprocess.py checks this).
 * Self-contained so Node can run it in that test.
 */
export interface Rgb { data: Uint8Array; width: number; height: number }   // packed RGB, row-major

const PRECISION_BITS = 32 - 8 - 2;
const ONE = 2 ** PRECISION_BITS;

function bicubic(x: number): number {
  const a = -0.5;
  x = Math.abs(x);
  if (x < 1) return ((a + 2) * x - (a + 3)) * x * x + 1;
  if (x < 2) return (((x - 5) * x + 8) * x - 4) * a;
  return 0;
}

/** Pillow precompute_coeffs + normalize_coeffs_8bpc. */
function coeffs(inSize: number, outSize: number) {
  const scale = inSize / outSize;
  const filterscale = Math.max(scale, 1);
  const support = 2 * filterscale;
  const ksize = Math.ceil(support) * 2 + 1;
  const bounds = new Int32Array(outSize * 2);
  const kk = new Int32Array(outSize * ksize);
  const k = new Float64Array(ksize);
  for (let xx = 0; xx < outSize; xx++) {
    const center = (xx + 0.5) * scale;
    const ss = 1 / filterscale;
    let xmin = Math.trunc(center - support + 0.5); if (xmin < 0) xmin = 0;
    let xmax = Math.trunc(center + support + 0.5); if (xmax > inSize) xmax = inSize;
    xmax -= xmin;
    let ww = 0;
    for (let x = 0; x < xmax; x++) { const w = bicubic((x + xmin - center + 0.5) * ss); k[x] = w; ww += w; }
    for (let x = 0; x < ksize; x++) {
      const v = x < xmax && ww !== 0 ? k[x] / ww : 0;
      kk[xx * ksize + x] = v < 0 ? Math.trunc(-0.5 + v * ONE) : Math.trunc(0.5 + v * ONE);
    }
    bounds[xx * 2] = xmin; bounds[xx * 2 + 1] = xmax;
  }
  return { ksize, bounds, kk };
}

// Integer sums reach ~2^30, beyond int32 multiply safety only in pathological cases; Number keeps them exact.
const clip8 = (v: number) => { const r = Math.floor(v / ONE); return r < 0 ? 0 : r > 255 ? 255 : r; };

export function pilBicubicResize(src: Rgb, outW: number, outH: number): Rgb {
  const { width: inW, height: inH, data } = src;
  const h = coeffs(inW, outW), v = coeffs(inH, outH);
  const needH = outW !== inW, needV = outH !== inH;
  // rows of the source the vertical pass will read (Pillow only resamples those horizontally)
  const yFirst = v.bounds[0];
  const yLast = v.bounds[outH * 2 - 2] + v.bounds[outH * 2 - 1];
  let mid: Rgb = src, yOff = 0;
  if (needH) {
    const rows = needV ? yLast - yFirst : inH;
    yOff = needV ? yFirst : 0;
    const out = new Uint8Array(outW * rows * 3);
    for (let y = 0; y < rows; y++) {
      const row = (y + yOff) * inW * 3;
      for (let xx = 0; xx < outW; xx++) {
        const xmin = h.bounds[xx * 2], xmax = h.bounds[xx * 2 + 1], kb = xx * h.ksize;
        let r = ONE / 2, g = ONE / 2, b = ONE / 2;
        for (let x = 0; x < xmax; x++) {
          const w = h.kk[kb + x], p = row + (x + xmin) * 3;
          r += data[p] * w; g += data[p + 1] * w; b += data[p + 2] * w;
        }
        const o = (y * outW + xx) * 3;
        out[o] = clip8(r); out[o + 1] = clip8(g); out[o + 2] = clip8(b);
      }
    }
    mid = { data: out, width: outW, height: rows };
  }
  if (!needV) return mid;
  const md = mid.data, mw = mid.width;
  const shift = needH ? yOff : 0;
  const out = new Uint8Array(mw * outH * 3);
  for (let yy = 0; yy < outH; yy++) {
    const ymin = v.bounds[yy * 2] - shift, ymax = v.bounds[yy * 2 + 1], kb = yy * v.ksize;
    for (let x = 0; x < mw; x++) {
      let r = ONE / 2, g = ONE / 2, b = ONE / 2;
      for (let y = 0; y < ymax; y++) {
        const w = v.kk[kb + y], p = ((y + ymin) * mw + x) * 3;
        r += md[p] * w; g += md[p + 1] * w; b += md[p + 2] * w;
      }
      const o = (yy * mw + x) * 3;
      out[o] = clip8(r); out[o + 1] = clip8(g); out[o + 2] = clip8(b);
    }
  }
  return { data: out, width: mw, height: outH };
}

/** Python's round(): halves go to the even neighbour. */
export function roundHalfEven(x: number): number {
  const f = Math.floor(x), d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

/** tf.image.resize(method='bilinear', antialias=False) in float32, like the server's NumPy version. */
export function tfBilinear(src: Rgb, outH: number, outW: number): Float32Array {
  const f = Math.fround;
  const coords = (outN: number, inN: number) => {
    const ratio = f(inN / outN);
    const lo = new Int32Array(outN), hi = new Int32Array(outN), w = new Float32Array(outN);
    for (let i = 0; i < outN; i++) {
      let x = f(f(f(i + 0.5) * ratio) - 0.5);
      x = Math.min(Math.max(x, 0), inN - 1);
      lo[i] = Math.floor(x); hi[i] = Math.min(lo[i] + 1, inN - 1); w[i] = f(x - lo[i]);
    }
    return { lo, hi, w };
  };
  const Y = coords(outH, src.height), X = coords(outW, src.width);
  const out = new Float32Array(outH * outW * 3);
  const d = src.data, W = src.width;
  for (let y = 0; y < outH; y++) {
    const wy = Y.w[y], r0 = Y.lo[y] * W, r1 = Y.hi[y] * W;
    for (let x = 0; x < outW; x++) {
      const wx = X.w[x], c0 = X.lo[x], c1 = X.hi[x];
      for (let c = 0; c < 3; c++) {
        const top = f(f(d[(r0 + c0) * 3 + c] * f(1 - wx)) + f(d[(r0 + c1) * 3 + c] * wx));
        const bot = f(f(d[(r1 + c0) * 3 + c] * f(1 - wx)) + f(d[(r1 + c1) * 3 + c] * wx));
        out[(y * outW + x) * 3 + c] = f(f(top * f(1 - wy)) + f(bot * wy));
      }
    }
  }
  return out;
}

/** Full pipeline → Float32Array [size, size, 3] in 0–255, ready for the model. */
export function preprocess(img: Rgb, size: number, storedShortSide = 256): Float32Array {
  let im = img;
  const scale = storedShortSide / Math.min(img.width, img.height);
  if (scale < 1) im = pilBicubicResize(img, roundHalfEven(img.width * scale), roundHalfEven(img.height * scale));
  const s = Math.min(im.width, im.height);
  const top = Math.floor((im.height - s) / 2), left = Math.floor((im.width - s) / 2);
  const crop = new Uint8Array(s * s * 3);
  for (let y = 0; y < s; y++) crop.set(im.data.subarray(((y + top) * im.width + left) * 3, ((y + top) * im.width + left + s) * 3), y * s * 3);
  return tfBilinear({ data: crop, width: s, height: s }, size, size);
}

/** RGBA (canvas / ImageBitmap pixels) → packed RGB. */
export function rgbaToRgb(rgba: Uint8ClampedArray | Uint8Array, width: number, height: number): Rgb {
  const out = new Uint8Array(width * height * 3);
  for (let i = 0, j = 0; i < rgba.length; i += 4, j += 3) { out[j] = rgba[i]; out[j + 1] = rgba[i + 1]; out[j + 2] = rgba[i + 2]; }
  return { data: out, width, height };
}
