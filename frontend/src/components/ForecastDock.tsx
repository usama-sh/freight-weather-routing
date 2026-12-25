import { useEffect, useRef, useState } from "react";
import { formatDuration, formatTimeWithZone, HOUR_MS } from "../format";
import { type Layer, LAYERS, RISK_COLOR, RISK_LABEL, RISKS, UNKNOWN_COLOR } from "../risk";

export const LAST_HOUR = 48;
const PLAYBACK_HOURS_PER_SECOND = 4;

interface Props {
  departure: number;
  hour: number;
  layer: Layer;
  loading: boolean;
  problem: string | null;
  onReload: () => void;
  onHour: (hour: number) => void;
  onLayer: (layer: Layer) => void;
}

export function ForecastDock(props: Props) {
  const { departure, hour, layer, loading, problem, onReload, onHour, onLayer } = props;
  const [playing, setPlaying] = useState(false);
  const latestHour = useRef(hour);
  latestHour.current = hour;

  useEffect(() => {
    if (!playing) return;
    let previous = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const next = latestHour.current + ((now - previous) / 1000) * PLAYBACK_HOURS_PER_SECOND;
      previous = now;
      onHour(Math.min(next, LAST_HOUR));
      if (next >= LAST_HOUR) setPlaying(false);
      else frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, onHour]);

  function togglePlay() {
    if (!playing && hour >= LAST_HOUR) onHour(0);
    setPlaying(!playing);
  }

  const moment = formatTimeWithZone(departure + hour * HOUR_MS);
  return (
    <section className="dock" aria-label="Forecast">
      <div className="dock-top">
        <div className="layers" role="group" aria-label="Heatmap layer">
          {(Object.keys(LAYERS) as Layer[]).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={name === layer}
              onClick={() => onLayer(name)}
            >
              {LAYERS[name].label}
            </button>
          ))}
        </div>
        <Legend layer={layer} />
      </div>
      <div className="timeline">
        <button
          type="button"
          className="play"
          onClick={togglePlay}
          aria-label={playing ? "Pause forecast" : "Play forecast"}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d={playing ? "M4 3h3v10H4zM9 3h3v10H9z" : "M4.5 2.5v11l9-5.5z"} />
          </svg>
        </button>
        <div className="track">
          <input
            type="range"
            min={0}
            max={LAST_HOUR}
            step={0.25}
            value={hour}
            aria-label="Hours after departure"
            aria-valuetext={moment}
            onChange={(event) => {
              setPlaying(false);
              onHour(Number(event.target.value));
            }}
          />
          <div className="ticks" aria-hidden="true">
            {[0, 12, 24, 36, 48].map((tick) => (
              <span key={tick}>{tick === 0 ? "Depart" : `+${tick}h`}</span>
            ))}
          </div>
        </div>
        <output>
          <strong>+{formatDuration(hour * 3600)}</strong> {moment}
        </output>
      </div>
      {loading && <p className="dock-note">Loading the heatmap…</p>}
      {problem && (
        <p className="dock-note">
          {problem} <button type="button" onClick={onReload}>Reload heatmap</button>
        </p>
      )}
    </section>
  );
}

function Legend({ layer }: { layer: Layer }) {
  const { unit, bands } = LAYERS[layer];
  return (
    <ul className="legend" aria-label="Risk colors">
      {RISKS.map((risk, i) => (
        <li key={risk}>
          <i style={{ background: RISK_COLOR[risk] }} />
          {layer === "risk" ? RISK_LABEL[risk] : i === 0 ? `0 ${unit}` : `${bands[i - 1]}+`}
        </li>
      ))}
      <li>
        <i style={{ background: UNKNOWN_COLOR }} />
        Unknown
      </li>
    </ul>
  );
}
