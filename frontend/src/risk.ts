/** How risk looks. The rules themselves live in the backend. */

import type { Risk } from "./api";

export const RISKS: Risk[] = ["low", "moderate", "high", "severe", "no_travel"];

export const RISK_LABEL: Record<Risk, string> = {
  low: "Low",
  moderate: "Moderate",
  high: "High",
  severe: "Severe",
  no_travel: "No Travel",
};

export const RISK_COLOR: Record<Risk, string> = {
  low: "#2f9e8f",
  moderate: "#f2c230",
  high: "#ee7f1f",
  severe: "#cf2436",
  no_travel: "#5a1a78",
};

/** Dark enough that colorblind drivers cannot mistake it for Low. */
export const UNKNOWN_COLOR = "#525d63";

export const riskColor = (risk: Risk | null) => (risk ? RISK_COLOR[risk] : UNKNOWN_COLOR);

export type Layer = "risk" | "wind_mph" | "rain_in_per_hr" | "snow_in_per_hr";

/** Where each risk band starts, for the legend and for coloring raw weather values. */
export const LAYERS: Record<Layer, { label: string; unit: string; bands: number[] }> = {
  risk: { label: "Risk", unit: "", bands: [1, 2, 3, 4] },
  wind_mph: { label: "Wind", unit: "mph", bands: [25, 35, 45, 55] },
  rain_in_per_hr: { label: "Rain", unit: "in/hr", bands: [0.1, 0.25, 0.5, 1] },
  snow_in_per_hr: { label: "Snow", unit: "in/hr", bands: [0.5, 1, 2, 3] },
};

/** Map a raw value onto a continuous 0 to 4 scale, where each whole number starts a band. */
export function toRiskScale(value: number, bands: number[]): number {
  let lower = 0;
  for (const [level, upper] of bands.entries()) {
    if (value < upper) return level + (value - lower) / (upper - lower);
    lower = upper;
  }
  return bands.length;
}
