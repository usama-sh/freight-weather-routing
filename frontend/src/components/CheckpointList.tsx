import { memo } from "react";
import type { Checkpoint, Route } from "../api";
import { formatTime } from "../format";
import { RISK_COLOR, RISK_LABEL, UNKNOWN_COLOR } from "../risk";

interface Props {
  route: Route;
  onPick: (eta: string) => void;
}

export const CheckpointList = memo(function CheckpointList({ route, onPick }: Props) {
  return (
    <section className="checkpoints">
      <h3>Route {route.id} checkpoints</h3>
      <ol>
        {route.checkpoints.map((checkpoint) => (
          <li key={checkpoint.mile}>
            <button type="button" onClick={() => onPick(checkpoint.eta)}>
              <i
                style={{
                  background: checkpoint.risk ? RISK_COLOR[checkpoint.risk] : UNKNOWN_COLOR,
                }}
              />
              <span className="mile">mi {Math.round(checkpoint.mile)}</span>
              <span className="eta">{formatTime(checkpoint.eta)}</span>
              <span className="conditions">{conditions(checkpoint)}</span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
});

export function conditions({ risk, weather, raised_by_load }: Checkpoint): string {
  if (!risk || !weather) return "No forecast";
  const parts = [`${RISK_LABEL[risk]}${raised_by_load ? " (raised by load)" : ""}`];
  parts.push(`${Math.round(weather.wind_mph)} mph wind`);
  if (weather.rain_in_per_hr >= 0.01) parts.push(`${weather.rain_in_per_hr.toFixed(2)} in/hr rain`);
  if (weather.snow_in_per_hr >= 0.01) parts.push(`${weather.snow_in_per_hr.toFixed(1)} in/hr snow`);
  return parts.join(", ");
}
