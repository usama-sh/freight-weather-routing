import { describe, expect, it } from "vitest";
import type { Checkpoint, Heatmap, Plan, Risk, Route } from "./api";
import { explainChoice, formatDuration } from "./format";
import { milesAlong, splitByRisk, truckPosition } from "./geo";
import { buildBlend, buildLevels } from "./heatmap";
import { LAYERS, toRiskScale } from "./risk";

const START = Date.parse("2026-12-26T14:00:00Z");

function checkpoint(mile: number, covered: number, hour: number, risk: Risk | null): Checkpoint {
  return {
    lat: 0,
    lon: 0,
    mile,
    eta: new Date(START + hour * 3_600_000).toISOString(),
    miles_covered: covered,
    risk,
    raised_by_load: false,
    weather: null,
  };
}

function route(changes: Partial<Route> = {}): Route {
  return {
    id: "A",
    highways: [],
    distance_miles: 100,
    duration_s: 7200,
    average_risk: 0,
    miles_by_risk: { low: 100, moderate: 0, high: 0, severe: 0, no_travel: 0 },
    unknown_miles: 0,
    geometry: [[-100, 0], [-99.5, 0], [-99, 0]],
    checkpoints: [
      checkpoint(0, 25, 0, "low"),
      checkpoint(50, 50, 0.5, "severe"),
      checkpoint(100, 25, 2, "severe"),
    ],
    ...changes,
  };
}

describe("route geometry", () => {
  it("matches the route's real distance", () => {
    expect(milesAlong(route()).map(Math.round)).toEqual([0, 50, 100]);
  });

  it("splits where the risk changes and merges equal neighbors", () => {
    const segments = splitByRisk(route());
    expect(segments.map((segment) => segment.risk)).toEqual(["low", "severe"]);
    expect(segments[0]!.coordinates.at(-1)![0]).toBeCloseTo(-99.75);
    expect(segments[1]!.coordinates[0]![0]).toBeCloseTo(-99.75);
    expect(segments[1]!.coordinates.at(-1)![0]).toBeCloseTo(-99);
  });

  it("moves the truck by ETA, not at an even speed", () => {
    const trip = route();
    const lonAt = (hour: number) => truckPosition(trip, milesAlong(trip), hour)[0];
    expect(lonAt(0)).toBe(-100);
    expect(lonAt(0.5)).toBeCloseTo(-99.5);
    expect(lonAt(1.25)).toBeCloseTo(-99.25);
    expect(lonAt(48)).toBe(-99);
  });
});

describe("risk scale", () => {
  it.each([[0, 0], [12.5, 0.5], [25, 1], [40, 2.5], [55, 4], [90, 4]])(
    "places %f mph of wind at %f",
    (mph, level) => expect(toRiskScale(mph, LAYERS.wind_mph.bands)).toBeCloseTo(level),
  );
});

describe("heatmap", () => {
  const cell = (lat: number, lon: number, risk: (number | null)[]) => ({
    lat,
    lon,
    risk,
    wind_mph: risk,
    rain_in_per_hr: risk,
    snow_in_per_hr: risk,
  });
  const heatmap: Heatmap = {
    snapshot_id: "s",
    start: "",
    hours: 1,
    step_degrees: 1,
    cells: [cell(0, 0, [0, 4]), cell(0, 1, [2, null]), cell(1, 0, [1, 1]), cell(1, 1, [1, 1])],
  };

  it("keeps missing values apart from low risk", () => {
    const levels = buildLevels(heatmap, "risk");
    expect(Array.from(levels.subarray(0, 3))).toEqual([0, 4, 2]);
    expect(levels[3]).toBeNaN();
  });

  it("covers the inside fully, fades at the edge, and never exceeds 1", () => {
    const box = { south: -1, north: 2, west: -1, east: 2 };
    const { coverage } = buildBlend(heatmap, 30, 30, box);
    expect(coverage[15 * 30 + 15]).toBeCloseTo(1);
    expect(coverage[0]).toBeLessThan(0.05);
    expect(Math.max(...coverage)).toBeLessThanOrEqual(1.0001);
  });
});

describe("explanation", () => {
  const plan = (...routes: Route[]) => ({ routes }) as Plan;
  const miles = (risk: Partial<Record<Risk, number>>) => ({ ...route().miles_by_risk, ...risk });

  it("names the first rule that separated the routes, and the time cost", () => {
    const stormy = route({ miles_by_risk: miles({ severe: 40 }) });
    const safe = route({ id: "B", duration_s: 9000 });
    expect(explainChoice(plan(safe, stormy))).toBe(
      "It has 40 mi less Severe risk than Route A. It takes 30m longer than the fastest route.",
    );
  });

  it("explains why the fastest route lost, even when it ranks last", () => {
    const blocked = route({ miles_by_risk: miles({ no_travel: 25 }) });
    const close = route({ id: "C", duration_s: 9300, average_risk: 0.2 });
    const best = route({ id: "B", duration_s: 9000 });
    expect(explainChoice(plan(best, close, blocked))).toBe(
      "It avoids the No Travel conditions on Route A. It takes 30m longer than the fastest route.",
    );
  });

  it("falls through to travel time when risk is equal", () => {
    expect(explainChoice(plan(route(), route({ id: "B", duration_s: 9000 })))).toBe(
      "Weather risk is equal, so the faster route wins.",
    );
  });

  it("formats durations", () => {
    expect([formatDuration(3900), formatDuration(3599), formatDuration(300)]).toEqual([
      "1h 05m",
      "1h 00m",
      "5m",
    ]);
  });
});
