/** Types and calls for the Django API. */

export type Risk = "low" | "moderate" | "high" | "severe" | "no_travel";
export type LonLat = [number, number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface TripRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  spacing_miles: number;
  sample_storm: boolean;
}

export interface Weather {
  wind_mph: number;
  gust_mph: number | null;
  rain_in_per_hr: number;
  snow_in_per_hr: number;
}

export interface Checkpoint {
  lat: number;
  lon: number;
  mile: number;
  eta: string;
  miles_covered: number;
  risk: Risk | null;
  raised_by_load: boolean;
  weather: Weather | null;
}

export interface Route {
  id: string;
  highways: string[];
  distance_miles: number;
  duration_s: number;
  average_risk: number | null;
  miles_by_risk: Record<Risk, number>;
  unknown_miles: number;
  geometry: LonLat[];
  checkpoints: Checkpoint[];
}

export interface Plan {
  snapshot_id: string;
  forecast_fetched_at: string;
  weather_source: "live" | "sample_storm";
  verdict: "recommended" | "do_not_depart" | "not_enough_data";
  recommended_route_id: string | null;
  routing: { engine: string; truck_aware: boolean };
  routes: Route[]; // Best first.
}

export interface HeatmapCell {
  lat: number;
  lon: number;
  risk: (number | null)[];
  wind_mph: (number | null)[];
  rain_in_per_hr: (number | null)[];
  snow_in_per_hr: (number | null)[];
}

export interface Heatmap {
  snapshot_id: string;
  start: string;
  hours: number;
  step_degrees: number;
  cells: HeatmapCell[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly fields: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const BASE_URL = `${import.meta.env.VITE_API_URL ?? ""}/api`;

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE_URL + path, init);
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError("Can't reach the server. Check your connection and try again.", "offline");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      body?.message ?? "Something went wrong on the server. Try again.",
      body?.code ?? "error",
      body?.fields,
    );
  }
  return body as T;
}

/** The free server sleeps when idle. Calling it on page load wakes it before it is needed. */
export function wakeServer(): void {
  fetch(`${BASE_URL}/health`).catch(() => undefined);
}

export function searchPlaces(query: string, signal: AbortSignal): Promise<{ places: Place[] }> {
  return request(`/geocode?q=${encodeURIComponent(query)}`, { signal });
}

export function planTrip(trip: TripRequest, signal: AbortSignal): Promise<Plan> {
  return request("/plans", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(trip),
    signal,
  });
}

export function fetchHeatmap(snapshotId: string, signal: AbortSignal): Promise<Heatmap> {
  return request(`/plans/${snapshotId}/heatmap`, { signal });
}
