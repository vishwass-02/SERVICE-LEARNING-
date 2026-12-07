/** Karnataka district headquarters (approximate coordinates) → a human place name for the farm, offline.
 *  Nearest HQ within 60 km is shown ("Kolar, Karnataka"); farther away the app shows coordinates instead. */
const HQ: [string, number, number][] = [
  ["Bengaluru Urban", 12.97, 77.59], ["Bengaluru Rural", 13.29, 77.54], ["Ramanagara", 12.72, 77.28], ["Kolar", 13.14, 78.13],
  ["Chikkaballapur", 13.43, 77.73], ["Tumakuru", 13.34, 77.10], ["Mandya", 12.52, 76.90], ["Mysuru", 12.30, 76.64],
  ["Chamarajanagar", 11.92, 76.94], ["Hassan", 13.00, 76.10], ["Kodagu", 12.42, 75.74], ["Chikkamagaluru", 13.32, 75.77],
  ["Dakshina Kannada", 12.91, 74.86], ["Udupi", 13.34, 74.75], ["Shivamogga", 13.93, 75.57], ["Davanagere", 14.46, 75.92],
  ["Chitradurga", 14.23, 76.40], ["Ballari", 15.14, 76.92], ["Vijayanagara", 15.27, 76.39], ["Koppal", 15.35, 76.15],
  ["Raichur", 16.20, 77.36], ["Yadgir", 16.77, 77.14], ["Kalaburagi", 17.33, 76.83], ["Bidar", 17.91, 77.52],
  ["Vijayapura", 16.83, 75.71], ["Bagalkot", 16.18, 75.70], ["Belagavi", 15.85, 74.50], ["Dharwad", 15.46, 75.01],
  ["Gadag", 15.43, 75.63], ["Haveri", 14.79, 75.40], ["Uttara Kannada", 14.81, 74.13],
];

function km(a: number, b: number, c: number, d: number) {
  const r = Math.PI / 180, x = (d - b) * r * Math.cos(((a + c) / 2) * r), y = (c - a) * r;
  return Math.sqrt(x * x + y * y) * 6371;
}

export function placeName(lat: number, lon: number): string {
  let best: [string, number] | null = null;
  for (const [n, a, b] of HQ) { const k = km(lat, lon, a, b); if (!best || k < best[1]) best = [n, k]; }
  return best && best[1] <= 60 ? `${best[0]}, Karnataka` : `${lat.toFixed(2)}°, ${lon.toFixed(2)}°`;
}
