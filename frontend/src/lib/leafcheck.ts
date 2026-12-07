/**
 * Demo-mode photo check (no trained model): looks at the colours in the photo to decide
 *   - is there a leaf at all?   (enough green, plant-coloured area)
 *   - how much of the leaf is spotted?   (brown / yellow patches inside leaf areas)
 * It is a heuristic for the demo, not a disease model: it cannot tell diseases apart, so it answers
 * "healthy" only for a clean leaf, a disease only for obvious spots, and "not sure" in between.
 */
export interface LeafCheck {
  isLeaf: boolean;
  leafShare: number;    // share of the photo that looks like leaf (0–1)
  lesionShare: number;  // share of the leaf area that is brown/yellow spots (0–1)
  offShare: number;     // share of the leaf interior whose colour differs from the leaf's own normal green (0–1)
}

const SIZE = 128;   // analyse a small copy: fast and enough for colour statistics
const CELL = 8;     // 16 x 16 grid of cells

function hsv(r: number, g: number, b: number) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  let h = 0;
  if (d) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60; if (h < 0) h += 360;
  }
  return { h, s: max ? d / max : 0, v: max / 255 };
}

type Px = 0 | 1 | 2 | 3;   // 0 other, 1 green, 2 yellow (chlorosis), 3 brown/dark spot
function classify(r: number, g: number, b: number): Px {
  const { h, s, v } = hsv(r, g, b);
  if (h >= 65 && h <= 170 && s > 0.18 && v > 0.12) return 1;
  if (h >= 40 && h < 65 && s > 0.25 && v > 0.3) return 2;
  if (h >= 5 && h < 40 && s > 0.25 && v > 0.1 && v < 0.8) return 3;
  if (v < 0.18 && v > 0.04) return 3;   // very dark necrotic spots
  return 0;
}

async function pixels(image: Blob): Promise<Uint8ClampedArray | null> {
  try {
    const bmp = await createImageBitmap(image);
    const can: OffscreenCanvas | HTMLCanvasElement = typeof OffscreenCanvas !== "undefined"
      ? new OffscreenCanvas(SIZE, SIZE) : Object.assign(document.createElement("canvas"), { width: SIZE, height: SIZE });
    const ctx = can.getContext("2d") as CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D | null;
    if (!ctx) return null;
    ctx.drawImage(bmp, 0, 0, SIZE, SIZE);
    bmp.close?.();
    return ctx.getImageData(0, 0, SIZE, SIZE).data;
  } catch {
    return null;   // not a decodable image (or no canvas): caller falls back
  }
}

type Mask = Uint8Array;
function dilate(m: Mask): Mask {
  const o = new Uint8Array(m.length);
  for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) {
    let on = 0;
    for (let dy = -1; dy <= 1 && !on; dy++) for (let dx = -1; dx <= 1; dx++) {
      const yy = y + dy, xx = x + dx;
      if (yy >= 0 && yy < SIZE && xx >= 0 && xx < SIZE && m[yy * SIZE + xx]) { on = 1; break; }
    }
    o[y * SIZE + x] = on;
  }
  return o;
}
function erode(m: Mask): Mask {
  const o = new Uint8Array(m.length);
  for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) {
    let on = 1;
    for (let dy = -1; dy <= 1 && on; dy++) for (let dx = -1; dx <= 1; dx++) {
      const yy = y + dy, xx = x + dx;
      if (yy < 0 || yy >= SIZE || xx < 0 || xx >= SIZE || !m[yy * SIZE + xx]) { on = 0; break; }
    }
    o[y * SIZE + x] = on;
  }
  return o;
}
/** Holes inside the mask (spots surrounded by leaf) become part of it: flood the outside from the borders. */
function fillHoles(m: Mask): Mask {
  const outside = new Uint8Array(m.length), stack: number[] = [];
  for (let i = 0; i < SIZE; i++) for (const p of [i, (SIZE - 1) * SIZE + i, i * SIZE, i * SIZE + SIZE - 1]) if (!m[p] && !outside[p]) { outside[p] = 1; stack.push(p); }
  while (stack.length) {
    const p = stack.pop()!, x = p % SIZE, y = (p - x) / SIZE;
    for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
      if (nx < 0 || ny < 0 || nx >= SIZE || ny >= SIZE) continue;
      const q = ny * SIZE + nx;
      if (!m[q] && !outside[q]) { outside[q] = 1; stack.push(q); }
    }
  }
  return outside.map((o) => (o ? 0 : 1)) as Mask;
}
const median = (xs: number[]) => { if (!xs.length) return 0; const a = [...xs].sort((p, q) => p - q); return a[a.length >> 1]; };

/** Share of the leaf (green area with its holes filled, edges trimmed) whose colour is off its own median green:
 *  a different hue, grey/white, or much darker. Catches grey and dull spots the brown/yellow count misses. */
function offColour(data: Uint8ClampedArray): number {
  const n = SIZE * SIZE, H = new Float32Array(n), V = new Float32Array(n);
  let green = new Uint8Array(n) as Mask;
  for (let i = 0; i < n; i++) {
    const c = hsv(data[i * 4], data[i * 4 + 1], data[i * 4 + 2]);
    H[i] = c.h; V[i] = c.v;
    green[i] = c.h >= 65 && c.h <= 170 && c.s > 0.18 && c.v > 0.12 ? 1 : 0;
  }
  let leaf = erode(erode(dilate(dilate(green))));          // close small gaps
  leaf = erode(erode(fillHoles(leaf)));                    // spots inside the leaf count; stay off the edges
  const gh: number[] = [], gv: number[] = [];
  let area = 0;
  for (let i = 0; i < n; i++) if (leaf[i]) { area++; if (green[i]) { gh.push(H[i]); gv.push(V[i]); } }
  if (area < n * 0.05) return 0;
  const mh = median(gh), mv = median(gv);
  let off = 0;
  for (let i = 0; i < n; i++) if (leaf[i] && (!green[i] || Math.abs(H[i] - mh) > 22 || V[i] < 0.6 * mv)) off++;
  return off / area;
}

export async function checkLeaf(image: Blob): Promise<LeafCheck | null> {
  const data = await pixels(image);
  if (!data) return null;
  const n = SIZE / CELL;
  const cells = Array.from({ length: n * n }, () => [0, 0, 0, 0]);
  let green = 0;
  for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) {
    const i = (y * SIZE + x) * 4;
    const c = classify(data[i], data[i + 1], data[i + 2]);
    if (c === 1) green++;
    cells[Math.floor(y / CELL) * n + Math.floor(x / CELL)][c]++;
  }
  const per = CELL * CELL;
  // a cell belongs to the leaf when it is mostly plant-coloured and has real green in it
  // (so bare soil, skin, wood or walls, which are brown but not green, are not counted as leaf)
  let leafCells = 0, leafPx = 0, spotPx = 0;
  for (const [, g, yl, br] of cells) {
    if (g + yl + br >= per * 0.6 && g >= per * 0.15) {
      leafCells++; leafPx += g + yl + br; spotPx += yl + br;
    }
  }
  const leafShare = leafCells / cells.length;
  const isLeaf = leafShare >= 0.12 && green / (SIZE * SIZE) >= 0.08;
  return { isLeaf, leafShare, lesionShare: leafPx ? spotPx / leafPx : 0, offShare: isLeaf ? offColour(data) : 0 };
}
