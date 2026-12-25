import { memo } from "react";
import type { Plan, Route } from "../api";
import { formatDuration, formatMiles } from "../format";
import { RISK_COLOR, RISK_LABEL, RISKS, UNKNOWN_COLOR } from "../risk";

interface Props {
  plan: Plan;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export const RouteCards = memo(function RouteCards({ plan, selectedId, onSelect }: Props) {
  const fastest = Math.min(...plan.routes.map((route) => route.duration_s));
  return (
    <section className="routes" aria-label="Routes, best first">
      {plan.routes.map((route) => (
        <button
          key={route.id}
          type="button"
          className="route"
          aria-pressed={route.id === selectedId}
          onClick={() => onSelect(route.id)}
        >
          <span className="route-id">{route.id}</span>
          <span className="route-main">
            <span className="route-top">
              <strong>{formatDuration(route.duration_s)}</strong>
              <span>{formatMiles(route.distance_miles)}</span>
              {route.id === plan.recommended_route_id && <em>Recommended</em>}
            </span>
            <span className="route-sub">
              {route.duration_s - fastest < 60
                ? "Fastest"
                : `${formatDuration(route.duration_s - fastest)} slower`}
              {route.highways.length > 0 && `, via ${route.highways.join(" and ")}`}
            </span>
            <span className="route-sub">
              {route.average_risk !== null && `Average risk ${route.average_risk.toFixed(2)} out of 4`}
            </span>
            <RiskBar route={route} />
          </span>
        </button>
      ))}
    </section>
  );
});

function RiskBar({ route }: { route: Route }) {
  const parts = [
    ...RISKS.map((risk) => ({
      label: RISK_LABEL[risk],
      color: RISK_COLOR[risk],
      miles: route.miles_by_risk[risk],
    })),
    { label: "Unknown", color: UNKNOWN_COLOR, miles: route.unknown_miles },
  ].filter((part) => part.miles > 0);
  return (
    <>
      <span className="risk-bar" aria-hidden="true">
        {parts.map((part) => (
          <i key={part.label} style={{ flexGrow: part.miles, background: part.color }} />
        ))}
      </span>
      <span className="risk-key">
        {parts.map((part) => (
          <span key={part.label}>
            <i style={{ background: part.color }} />
            {part.label} {formatMiles(part.miles)}
          </span>
        ))}
      </span>
    </>
  );
}
