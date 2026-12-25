import type { Checkpoint, Plan, Risk, Route } from "./api";
import { RISK_LABEL } from "./risk";

export const HOUR_MS = 3_600_000;
/** Matches AVERAGE_RISK_TIE in the backend's domain/planning.py. */
const AVERAGE_RISK_TIE = 0.05;

const time = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});
const timeWithZone = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZoneName: "short",
});

export const formatTime = (moment: string | number) => time.format(new Date(moment));
export const formatTimeWithZone = (moment: string | number) => timeWithZone.format(new Date(moment));
export const formatMiles = (miles: number) => `${Math.round(miles).toLocaleString("en-US")} mi`;

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours}h ${String(minutes % 60).padStart(2, "0")}m` : `${minutes}m`;
}

export function conditions({ risk, weather, raised_by_load }: Checkpoint): string {
  if (!risk || !weather) return "No forecast";
  const parts = [`${RISK_LABEL[risk]}${raised_by_load ? " (raised by load)" : ""}`];
  parts.push(`${Math.round(weather.wind_mph)} mph wind`);
  if (weather.rain_in_per_hr >= 0.01) parts.push(`${weather.rain_in_per_hr.toFixed(2)} in/hr rain`);
  if (weather.snow_in_per_hr >= 0.01) parts.push(`${weather.snow_in_per_hr.toFixed(1)} in/hr snow`);
  return parts.join(", ");
}

/** Why the top route won, by the first of the brief's ranking rules that decided it. */
export function explainChoice(plan: Plan): string {
  const [best, next] = plan.routes as [Route, Route | undefined];
  if (!next) return "It is the only route found.";
  const fastest = plan.routes.reduce((a, b) => (b.duration_s < a.duration_s ? b : a));
  const extra = best.duration_s - fastest.duration_s;
  if (extra < 60) return reason(best, next);
  // Drivers want to know why they are not taking the fastest route.
  return `${reason(best, fastest)} Route ${best.id} takes ${formatDuration(extra)} longer than the fastest route.`;
}

function reason(best: Route, next: Route): string {
  if (next.unknown_miles > 0) return `Route ${next.id} is missing some weather data.`;
  if (next.miles_by_risk.no_travel > 0) return `It avoids the No Travel conditions on Route ${next.id}.`;
  const levels: [Risk, string][] = [["severe", "Severe"], ["high", "High"]];
  for (const [risk, label] of levels) {
    const saved = next.miles_by_risk[risk] - best.miles_by_risk[risk];
    if (saved > 0.05) return `It has ${formatMiles(Math.max(saved, 1))} less ${label} risk than Route ${next.id}.`;
  }
  if ((next.average_risk ?? 0) - (best.average_risk ?? 0) > AVERAGE_RISK_TIE + 0.0005) {
    return `It has a lower average risk than Route ${next.id}.`;
  }
  return "Weather risk is about equal, so the faster route wins.";
}
