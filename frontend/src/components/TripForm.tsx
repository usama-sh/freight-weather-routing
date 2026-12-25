import { memo, useState } from "react";
import type { ApiError, Place, TripRequest } from "../api";
import { PlaceInput } from "./PlaceInput";

const SPACINGS = [10, 25, 50];
const EXAMPLE_ORIGIN: Place = { label: "Dallas, Texas", lat: 32.77627, lon: -96.79686 };
const EXAMPLE_DESTINATION: Place = { label: "Houston, Texas", lat: 29.75894, lon: -95.3677 };

interface Props {
  busy: boolean;
  error: ApiError | null;
  onSubmit: (trip: TripRequest) => void;
}

export const TripForm = memo(function TripForm({ busy, error, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(EXAMPLE_ORIGIN);
  const [destination, setDestination] = useState<Place | null>(EXAMPLE_DESTINATION);
  const [departure, setDeparture] = useState(nextFullHour);
  const [load, setLoad] = useState("42000");
  const [spacing, setSpacing] = useState(25);
  const [sampleStorm, setSampleStorm] = useState(false);
  const [problems, setProblems] = useState<Record<string, string>>({});

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const found: Record<string, string> = {};
    if (!origin) found.origin = "Pick a place from the list.";
    if (!destination) found.destination = "Pick a place from the list.";
    if (!departure) found.departure = "Choose a date and time.";
    if (load.trim() === "" || !(Number(load) >= 0)) found.load_lb = "Enter a weight in pounds.";
    setProblems(found);
    if (Object.keys(found).length > 0 || !origin || !destination) return;
    onSubmit({
      origin,
      destination,
      departure: new Date(departure).toISOString(),
      load_lb: Number(load),
      spacing_miles: spacing,
      sample_storm: sampleStorm,
    });
  }

  const problem = (field: string) => problems[field] ?? firstMessage(error?.fields[field]);
  return (
    <form className="trip" onSubmit={submit} noValidate>
      <div className="ends">
        <PlaceInput label="From" value={origin} error={problem("origin")} onChange={setOrigin} />
        <PlaceInput
          label="To"
          value={destination}
          error={problem("destination")}
          onChange={setDestination}
        />
        <button
          type="button"
          className="swap"
          aria-label="Swap origin and destination"
          disabled={!origin || !destination}
          onClick={() => {
            setOrigin(destination);
            setDestination(origin);
          }}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M5 13V3M2.5 5.5 5 3l2.5 2.5M11 3v10M8.5 10.5 11 13l2.5-2.5" />
          </svg>
        </button>
      </div>
      <div className="pair">
        <Field label="Departs (your time)" error={problem("departure")}>
          <input
            type="datetime-local"
            value={departure}
            onChange={(event) => setDeparture(event.target.value)}
          />
        </Field>
        <Field label="Load (lb)" error={problem("load_lb")}>
          <input
            type="number"
            inputMode="numeric"
            min={0}
            step={500}
            value={load}
            onChange={(event) => setLoad(event.target.value)}
          />
        </Field>
      </div>
      <fieldset className="spacing">
        <legend>Check weather every</legend>
        {SPACINGS.map((miles) => (
          <label key={miles}>
            <input
              type="radio"
              name="spacing"
              checked={spacing === miles}
              onChange={() => setSpacing(miles)}
            />
            <span>{miles} mi</span>
          </label>
        ))}
      </fieldset>
      <label className="storm">
        <input
          type="checkbox"
          checked={sampleStorm}
          onChange={(event) => setSampleStorm(event.target.checked)}
        />
        <span>
          Use a sample storm
          <small>Replaces the live forecast with an invented one</small>
        </span>
      </label>
      {error && Object.keys(error.fields).length === 0 && (
        <p className="message error" role="alert">
          {error.message}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Comparing routes…" : "Compare routes"}
      </button>
    </form>
  );
});

function Field(props: { label: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="field">
      <label>
        {props.label}
        {props.children}
      </label>
      {props.error && (
        <p className="message error" role="alert">
          {props.error}
        </p>
      )}
    </div>
  );
}

function nextFullHour(): string {
  const now = new Date();
  now.setHours(now.getHours() + 1, 0, 0, 0);
  // datetime-local wants local time without a zone.
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function firstMessage(value: unknown): string | undefined {
  if (typeof value === "string") return value;
  if (value && typeof value === "object") return firstMessage(Object.values(value)[0]);
  return undefined;
}
