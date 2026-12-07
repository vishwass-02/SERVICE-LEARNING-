/** Original illustration for the Home hero card: a dewy tomato plant with ripe fruit. Pure SVG (no photo download,
 *  works offline, ~3 kB). Decorative: hidden from screen readers. */
export default function TomatoArt({ className }: { className?: string }) {
  const leaves: [number, number, number, number][] = [
    // x, y, rotation, scale
    [150, 46, -28, 1.25], [196, 30, 12, 1.1], [240, 58, 38, 1.15], [118, 108, -8, 1.05], [262, 118, 62, 1.0],
    [176, 92, 24, 0.9], [96, 170, -40, 0.95], [214, 150, -18, 0.85], [280, 196, 80, 0.9], [130, 214, 10, 0.8],
  ];
  const drops: [number, number, number][] = [
    [140, 60, 2.6], [205, 40, 2.2], [232, 70, 2.8], [122, 116, 2.2], [258, 126, 2.4], [186, 98, 1.8], [104, 172, 2.2],
    [222, 156, 2], [176, 186, 3], [214, 206, 2.6], [252, 182, 2.2], [196, 232, 2.4], [150, 160, 1.6],
  ];
  return (
    <svg viewBox="0 0 300 260" preserveAspectRatio="xMidYMid slice" className={className} aria-hidden="true" focusable="false">
      <defs>
        <radialGradient id="ta-bg" cx="65%" cy="40%" r="80%">
          <stop offset="0" stopColor="#3f7a34" /><stop offset="0.55" stopColor="#1f4d22" /><stop offset="1" stopColor="#0f2c15" />
        </radialGradient>
        <linearGradient id="ta-leaf" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7cc455" /><stop offset="0.55" stopColor="#3f9136" /><stop offset="1" stopColor="#246b25" />
        </linearGradient>
        <radialGradient id="ta-fruit" cx="38%" cy="32%" r="70%">
          <stop offset="0" stopColor="#ff8a5c" /><stop offset="0.35" stopColor="#ee3b24" /><stop offset="0.8" stopColor="#b5160f" />
          <stop offset="1" stopColor="#7c0d08" />
        </radialGradient>
        <radialGradient id="ta-drop" cx="35%" cy="30%" r="70%">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0.95" /><stop offset="0.5" stopColor="#ffffff" stopOpacity="0.35" />
          <stop offset="1" stopColor="#ffffff" stopOpacity="0.08" />
        </radialGradient>
        <filter id="ta-blur"><feGaussianBlur stdDeviation="6" /></filter>
        <symbol id="ta-leaflet" viewBox="-2 -16 66 32" overflow="visible">
          <path d="M0 0 C10 -14 30 -17 44 -10 L48 -12 L50 -7 L56 -7 L55 -3 L62 0 L55 3 L56 7 L50 7 L48 12 L44 10 C30 17 10 14 0 0 Z"
                fill="url(#ta-leaf)" />
          <path d="M2 0 L58 0 M20 0 L30 -8 M34 0 L44 -6 M20 0 L30 8 M34 0 L44 6" stroke="#c9eba9" strokeOpacity="0.55" strokeWidth="1.2" fill="none" />
        </symbol>
      </defs>
      <rect width="300" height="260" fill="url(#ta-bg)" />
      {/* soft out-of-focus foliage behind */}
      <g filter="url(#ta-blur)" opacity="0.55">
        <circle cx="70" cy="40" r="34" fill="#4f8f3c" /><circle cx="290" cy="20" r="40" fill="#5c9a44" />
        <circle cx="40" cy="220" r="40" fill="#2f6a2b" /><circle cx="300" cy="250" r="36" fill="#3b7a32" />
      </g>
      {/* stems */}
      <g stroke="#3d7a2c" strokeLinecap="round" fill="none">
        <path d="M120 270 C140 200 150 140 200 60" strokeWidth="7" />
        <path d="M162 150 C200 140 230 150 262 200" strokeWidth="4.5" />
        <path d="M178 118 C150 100 130 96 112 110" strokeWidth="4" />
        <path d="M190 84 C214 70 232 66 246 60" strokeWidth="4" />
      </g>
      {leaves.map(([x, y, r, s], i) => (
        <use key={i} href="#ta-leaflet" x="-31" y="-16" width="66" height="32"
             transform={`translate(${x} ${y}) rotate(${r}) scale(${s * 1.45})`} />
      ))}
      {/* fruit: [cx, cy, r] */}
      {([[204, 196, 34], [256, 214, 30], [168, 230, 26], [236, 150, 22]] as const).map(([cx, cy, r], i) => (
        <g key={i}>
          <circle cx={cx} cy={cy + 3} r={r} fill="#000" opacity="0.18" />
          <circle cx={cx} cy={cy} r={r} fill="url(#ta-fruit)" />
          <ellipse cx={cx - r * 0.35} cy={cy - r * 0.4} rx={r * 0.28} ry={r * 0.16} fill="#fff" opacity="0.55" transform={`rotate(-30 ${cx - r * 0.35} ${cy - r * 0.4})`} />
          <path transform={`translate(${cx} ${cy - r + 3}) scale(${r / 30})`}
                d="M0 0 L-12 -3 L-4 -2 L-9 -10 L-1 -4 L0 -13 L2 -4 L10 -10 L5 -2 L13 -2 L4 1 Z" fill="#3f8f2f" />
        </g>
      ))}
      {drops.map(([x, y, r], i) => (
        <g key={`d${i}`}><circle cx={x} cy={y} r={r} fill="url(#ta-drop)" /><circle cx={x - r * 0.3} cy={y - r * 0.3} r={r * 0.3} fill="#fff" /></g>
      ))}
    </svg>
  );
}
