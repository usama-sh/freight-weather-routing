import { memo } from "react";
import type { Route } from "../api";
import { conditions, formatTime } from "../format";
import { riskColor } from "../risk";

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
              <i style={{ background: riskColor(checkpoint.risk) }} />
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
