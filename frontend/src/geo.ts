/** Positions along a route, for coloring its line and moving the truck. */

import type { LonLat, Risk, Route } from "./api";

const HOUR_MS = 3_600_000;

export interface RiskSegment {
  risk: Risk | null;
  coordinates: LonLat[];
}

export function milesAlong(route: Route): number[] {
  const miles = [0];
  for (let i = 1; i < route.geometry.length; i++) {
    miles.push(miles[i - 1]! + milesBetween(route.geometry[i - 1]!, route.geometry[i]!));
  }
  // The drawn line is simplified and so slightly short. Stretch it to the real distance.
  const scale = route.distance_miles / (miles.at(-1) || 1);
  return miles.map((mile) => mile * scale);
}

/** Cut the route where one checkpoint's stretch ends and the next begins. */
export function splitByRisk(route: Route): RiskSegment[] {
  const miles = milesAlong(route);
  const segments: RiskSegment[] = [];
  let start = 0;
  for (const checkpoint of route.checkpoints) {
    const end = start + checkpoint.miles_covered;
    const last = segments.at(-1);
    const coordinates = slice(route.geometry, miles, start, end);
    if (last && last.risk === checkpoint.risk) last.coordinates.push(...coordinates.slice(1));
    else segments.push({ risk: checkpoint.risk, coordinates });
    start = end;
  }
  return segments;
}

/** Where the truck is, a number of hours after departure. It stays put after arriving. */
export function truckPosition(route: Route, miles: number[], hour: number): LonLat {
  const stops = route.checkpoints;
  const departure = Date.parse(stops[0]!.eta);
  const now = departure + hour * HOUR_MS;
  const next = stops.findIndex((stop) => Date.parse(stop.eta) > now);
  if (next === -1) return route.geometry.at(-1)!;
  if (next === 0) return route.geometry[0]!;
  const before = stops[next - 1]!;
  const after = stops[next]!;
  const from = Date.parse(before.eta);
  const share = (now - from) / (Date.parse(after.eta) - from);
  return pointAt(route.geometry, miles, before.mile + (after.mile - before.mile) * share);
}

export function pointAt(line: LonLat[], miles: number[], mile: number): LonLat {
  let low = 0;
  let high = miles.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (miles[middle]! <= mile) low = middle;
    else high = middle;
  }
  const gap = miles[high]! - miles[low]!;
  const share = gap > 0 ? Math.min(Math.max((mile - miles[low]!) / gap, 0), 1) : 0;
  const [lonA, latA] = line[low]!;
  const [lonB, latB] = line[high]!;
  return [lonA + (lonB - lonA) * share, latA + (latB - latA) * share];
}

function slice(line: LonLat[], miles: number[], start: number, end: number): LonLat[] {
  const inside = line.filter((_, i) => miles[i]! > start && miles[i]! < end);
  return [pointAt(line, miles, start), ...inside, pointAt(line, miles, end)];
}

function milesBetween([lonA, latA]: LonLat, [lonB, latB]: LonLat): number {
  const radians = Math.PI / 180;
  const x = (lonB - lonA) * radians * Math.cos(((latA + latB) / 2) * radians);
  const y = (latB - latA) * radians;
  return Math.hypot(x, y) * 3958.8;
}
