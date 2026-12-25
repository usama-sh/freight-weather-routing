import { memo } from "react";
import type { Plan } from "../api";
import { explainChoice, formatTimeWithZone } from "../format";

export const Verdict = memo(function Verdict({ plan, onRetry }: { plan: Plan; onRetry: () => void }) {
  return (
    <section className={`verdict ${plan.verdict}`}>
      {plan.verdict === "recommended" && (
        <>
          <h2>Take Route {plan.recommended_route_id}</h2>
          <p>{explainChoice(plan)}</p>
        </>
      )}
      {plan.verdict === "do_not_depart" && (
        <>
          <h2>Do not depart</h2>
          <p>Every route has No Travel conditions for this load. Try a later departure.</p>
        </>
      )}
      {plan.verdict === "not_enough_data" && (
        <>
          <h2>Not enough weather data</h2>
          <p>
            Some forecasts didn't load, so no route can be called safe. The free weather service
            limits requests per minute.
          </p>
          <button type="button" onClick={onRetry}>
            Load the missing forecasts
          </button>
        </>
      )}
      <ul className="notes">
        {plan.weather_source === "sample_storm" ? (
          <li className="sample">Sample storm. This is not real weather.</li>
        ) : (
          <li>Forecast loaded {formatTimeWithZone(plan.forecast_fetched_at)}</li>
        )}
        <li>
          {plan.routing.truck_aware
            ? "Truck driving times, without rest stops"
            : "Car driving times, without rest stops. Truck routing isn't available for this trip."}
        </li>
        {plan.routes.length < 3 && <li>Only {plan.routes.length} distinct routes were found.</li>}
      </ul>
    </section>
  );
});
