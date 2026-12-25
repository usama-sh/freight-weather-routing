import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, fetchHeatmap, type Heatmap, type Plan, planTrip, type TripRequest } from "./api";
import { CheckpointList } from "./components/CheckpointList";
import { ForecastDock, LAST_HOUR } from "./components/ForecastDock";
import { MapView } from "./components/MapView";
import { RouteCards } from "./components/RouteCards";
import { TripForm } from "./components/TripForm";
import { Verdict } from "./components/Verdict";
import { Working } from "./components/Working";
import { HOUR_MS } from "./format";
import type { Layer } from "./risk";

const isPhone = () => window.matchMedia("(max-width: 820px)").matches;

export function App() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hour, setHour] = useState(0);
  const [layer, setLayer] = useState<Layer>("risk");
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [heatmapError, setHeatmapError] = useState<string | null>(null);

  const stage = useRef<HTMLElement>(null);
  const running = useRef<AbortController | null>(null);
  const lastTrip = useRef<TripRequest | null>(null);
  useEffect(() => () => running.current?.abort(), []);

  const loadHeatmap = useCallback(async (snapshotId: string, signal: AbortSignal) => {
    setHeatmap(null);
    setHeatmapError(null);
    try {
      setHeatmap(await fetchHeatmap(snapshotId, signal));
    } catch (problem) {
      if (!signal.aborted) setHeatmapError(asApiError(problem).message);
    }
  }, []);

  const submit = useCallback(async (trip: TripRequest) => {
    running.current?.abort();
    const controller = new AbortController();
    running.current = controller;
    lastTrip.current = trip;
    setPlanning(true);
    setError(null);
    try {
      const nextPlan = await planTrip(trip, controller.signal);
      setPlan(nextPlan);
      setSelectedId(nextPlan.routes[0]!.id);
      setHour(0);
      setPlanning(false);
      // Routes show first. The heatmap follows, from the same forecast snapshot.
      await loadHeatmap(nextPlan.snapshot_id, controller.signal);
    } catch (problem) {
      if (controller.signal.aborted) return;
      setError(asApiError(problem));
      setPlanning(false);
      // An old result under a new trip would look like the answer to it.
      setPlan(null);
      setHeatmap(null);
    }
  }, [loadHeatmap]);

  // On a phone the map sits below the form, so bring the new result into view.
  useEffect(() => {
    if (plan && isPhone()) stage.current?.scrollIntoView();
  }, [plan]);

  const retry = useCallback(() => {
    if (lastTrip.current) void submit(lastTrip.current);
  }, [submit]);

  const reloadHeatmap = useCallback(() => {
    if (plan && running.current) void loadHeatmap(plan.snapshot_id, running.current.signal);
  }, [plan, loadHeatmap]);

  // A cell with no values at all failed to load. Later hours can be missing for good.
  const hasGaps = useMemo(
    () => heatmap?.cells.some((cell) => cell.risk.every((value) => value === null)) ?? false,
    [heatmap],
  );
  const heatmapProblem = heatmapError
    ? `The heatmap didn't load. ${heatmapError}`
    : hasGaps
      ? "Some weather didn't load and shows as grey. Wait a minute, then reload it."
      : null;

  const selected = useMemo(
    () => plan?.routes.find((route) => route.id === selectedId) ?? null,
    [plan, selectedId],
  );
  const departure = selected ? Date.parse(selected.checkpoints[0]!.eta) : null;

  const showCheckpoint = useCallback(
    (eta: string) => {
      if (departure !== null) setHour(Math.min((Date.parse(eta) - departure) / HOUR_MS, LAST_HOUR));
      if (isPhone()) stage.current?.scrollIntoView();
    },
    [departure],
  );

  return (
    <div className="app">
      <aside className="panel">
        <header className="masthead">
          <h1>Clear Haul</h1>
          <p>Weather-aware truck routing</p>
        </header>
        <TripForm onSubmit={submit} busy={planning} error={error} />
        <div className="results" aria-busy={planning}>
          <div aria-live="polite">
            {planning && <Working />}
            {plan && !planning && <Verdict plan={plan} onRetry={retry} />}
          </div>
          {plan && !planning && (
            <>
              <RouteCards plan={plan} selectedId={selectedId} onSelect={setSelectedId} />
              {selected && <CheckpointList route={selected} onPick={showCheckpoint} />}
            </>
          )}
        </div>
      </aside>
      <main className="stage" ref={stage}>
        <MapView
          plan={plan}
          selected={selected}
          heatmap={heatmap}
          layer={layer}
          hour={hour}
          onSelect={setSelectedId}
        />
        {plan && departure !== null && (
          <ForecastDock
            departure={departure}
            hour={hour}
            layer={layer}
            loading={!heatmap && !heatmapError}
            problem={heatmapProblem}
            onReload={reloadHeatmap}
            onHour={setHour}
            onLayer={setLayer}
          />
        )}
      </main>
    </div>
  );
}

function asApiError(problem: unknown): ApiError {
  return problem instanceof ApiError
    ? problem
    : new ApiError("Something went wrong. Try again.", "error");
}
