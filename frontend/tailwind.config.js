/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // theme colours (src/lib/theme.ts, values in index.css): the name `forest` is historical — it is the brand colour
        forest: { DEFAULT: "rgb(var(--brand) / <alpha-value>)", 50: "rgb(var(--brand-50) / <alpha-value>)",
                  100: "rgb(var(--brand-100) / <alpha-value>)", 300: "rgb(var(--brand-300) / <alpha-value>)",
                  700: "rgb(var(--brand) / <alpha-value>)", 800: "rgb(var(--brand-800) / <alpha-value>)" },
        leaf: { DEFAULT: "rgb(var(--accent) / <alpha-value>)", 600: "rgb(var(--accent) / <alpha-value>)" },
        paper: "rgb(var(--paper) / <alpha-value>)",
        tile: "rgb(var(--tile) / <alpha-value>)",          // tinted tile (weather)
        ok: { DEFAULT: "#166534", bg: "#DCFCE7" },         // healthy: green in every theme
        ink: { DEFAULT: "#18251C", soft: "#4A5A4F", faint: "#7A897E" },
        warn: { DEFAULT: "#B45309", bg: "#FEF3C7" },
        danger: { DEFAULT: "#B91C1C", bg: "#FEE2E2" },
        info: { DEFAULT: "#1D4ED8", bg: "#DBEAFE" },
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans Kannada", "Noto Sans Devanagari", "system-ui", "sans-serif"],
      },
      borderRadius: { card: "16px" },
      minHeight: { touch: "48px" },
      minWidth: { touch: "48px" },
    },
  },
  plugins: [],
};
