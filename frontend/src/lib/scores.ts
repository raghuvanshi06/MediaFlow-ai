/**
 * The one scoring scale.
 *
 * Every score, urgency and confidence indicator in the app reads its colour
 * from here, so no component picks its own and the ramp means the same thing
 * on every screen.
 */

export type Tone = "critical" | "low" | "mid" | "high" | "elite";

const STOPS: [number, Tone][] = [
  [80, "elite"],
  [60, "high"],
  [40, "mid"],
  [20, "low"],
];

export function toneFor(value: number): Tone {
  for (const [threshold, tone] of STOPS) {
    if (value >= threshold) return tone;
  }
  return "critical";
}

export const TONE_TEXT: Record<Tone, string> = {
  critical: "text-danger",
  low: "text-warning",
  mid: "text-yellow-400",
  high: "text-success",
  elite: "text-cyan-400",
};

export const TONE_STROKE: Record<Tone, string> = {
  critical: "stroke-danger",
  low: "stroke-warning",
  mid: "stroke-yellow-400",
  high: "stroke-success",
  elite: "stroke-cyan-400",
};

export const TONE_BG: Record<Tone, string> = {
  critical: "bg-danger/12 text-danger",
  low: "bg-warning/12 text-warning",
  mid: "bg-yellow-400/12 text-yellow-400",
  high: "bg-success/12 text-success",
  elite: "bg-cyan-400/12 text-cyan-400",
};

/** Competition is inverted: low competition is the good outcome. */
export function competitionTone(verdict: string): Tone {
  if (verdict === "LOW") return "high";
  if (verdict === "MEDIUM") return "mid";
  return "critical";
}
