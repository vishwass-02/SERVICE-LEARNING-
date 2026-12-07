/** Colour themes. Each is a set of CSS variables (index.css, [data-theme=...]) that Tailwind's `forest`, `paper`,
 *  `leaf` and `tile` colours read, so switching re-colours every screen at once. Status colours (amber warnings,
 *  red danger, green healthy) stay fixed in every theme so their meaning never changes. */
export type ThemeId = "terracotta" | "indigo" | "teal" | "forest";

export const THEMES: { id: ThemeId; swatch: [string, string]; statusBar: string }[] = [
  { id: "terracotta", swatch: ["#7A2E1C", "#FBF1E7"], statusBar: "#7A2E1C" },
  { id: "indigo", swatch: ["#2E3577", "#F0F2FB"], statusBar: "#2E3577" },
  { id: "teal", swatch: ["#0E4D4A", "#EDF6F4"], statusBar: "#0E4D4A" },
  { id: "forest", swatch: ["#14532D", "#F5F7F2"], statusBar: "#14532D" },
];
export const DEFAULT_THEME: ThemeId = "terracotta";
const KEY = "ph.theme";

export function currentTheme(): ThemeId {
  try {
    const v = localStorage.getItem(KEY) as ThemeId | null;
    return v && THEMES.some((t) => t.id === v) ? v : DEFAULT_THEME;
  } catch { return DEFAULT_THEME; }
}

export function applyTheme(id: ThemeId = currentTheme()) {
  document.documentElement.dataset.theme = id;
  const t = THEMES.find((x) => x.id === id)!;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t.statusBar);
  window.dispatchEvent(new CustomEvent("ph:theme", { detail: id }));
}

export function setTheme(id: ThemeId) {
  try { localStorage.setItem(KEY, id); } catch { /* private mode: still applies for this visit */ }
  applyTheme(id);
}

/** Read a theme colour for SVG/canvas drawing (charts, QR codes). */
export const themeColor = (v: "--brand" | "--brand-800" | "--paper") =>
  `rgb(${getComputedStyle(document.documentElement).getPropertyValue(v).trim() || "20 83 45"})`;
