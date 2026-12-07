/**
 * Spoken navigation commands (Phase 9). Pure and self-contained so it can be unit-tested in Node
 * (backend/tests/test_voice_commands.py). Order matters: more specific phrases are checked first
 * ("disease risk" before "disease"), and a match anywhere in the transcript counts.
 */
export type Destination = "/scan" | "/plants" | "/weather" | "/alerts" | "/history" | "/library" | "/home";

const COMMANDS: [Destination, string[]][] = [
  ["/alerts", ["disease risk", "risk", "alert", "warning", "ರೋಗದ ಅಪಾಯ", "ಅಪಾಯ", "ಎಚ್ಚರಿಕೆ", "रोग का खतरा", "खतरा", "ख़तरा", "चेतावनी", "अलर्ट"]],
  ["/scan", ["scan", "photo", "picture", "camera", "check leaf", "ಸ್ಕ್ಯಾನ್", "ಫೋಟೋ", "ಕ್ಯಾಮೆರಾ", "ಎಲೆ ಪರೀಕ್ಷೆ", "स्कैन", "फ़ोटो", "फोटो", "कैमरा", "पत्ती जांच"]],
  ["/weather", ["weather", "rain", "forecast", "spray", "ಹವಾಮಾನ", "ಮಳೆ", "ಸಿಂಪಡಣೆ", "मौसम", "बारिश", "छिड़काव"]],
  ["/history", ["history", "past scans", "old scans", "ಇತಿಹಾಸ", "ಹಿಂದಿನ ಸ್ಕ್ಯಾನ್", "इतिहास", "पुराने स्कैन"]],
  ["/plants", ["my plants", "plants", "plant", "plot", "ನನ್ನ ಗಿಡ", "ಗಿಡ", "ಸಸ್ಯ", "मेरे पौधे", "पौधे", "पौधा"]],
  ["/library", ["library", "diseases", "disease", "ಗ್ರಂಥಾಲಯ", "ರೋಗಗಳು", "ರೋಗ", "पुस्तकालय", "बीमारियां", "रोग"]],
  ["/home", ["home", "start", "ಮುಖಪುಟ", "ಮನೆ", "होम", "मुख्य"]],
];

const norm = (s: string) => s.toLowerCase().normalize("NFC").replace(/[.,!?।]/g, " ").replace(/\s+/g, " ").trim();

/** First destination whose phrase appears in any of the recognised alternatives, else null. */
export function matchCommand(alternatives: string[]): Destination | null {
  for (const alt of alternatives.map(norm)) {
    for (const [dest, phrases] of COMMANDS) {
      if (phrases.some((p) => { const q = norm(p); return /^[a-z ]+$/.test(q) ? new RegExp(`(^| )${q}( |$)`).test(alt) : alt.includes(q); })) return dest;
    }
  }
  return null;
}
