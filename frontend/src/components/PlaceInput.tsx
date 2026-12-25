import { useEffect, useId, useRef, useState } from "react";
import { type Place, searchPlaces } from "../api";

const DEBOUNCE_MS = 250;

interface Props {
  label: string;
  value: Place | null;
  error?: string;
  onChange: (place: Place | null) => void;
}

/** A search box that only accepts a place picked from the list. */
export function PlaceInput({ label, value, error, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? "");
  const [places, setPlaces] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [status, setStatus] = useState("");
  const typed = useRef(false);

  // The parent can change the value too, when it swaps the two ends.
  useEffect(() => {
    if (value) setText(value.label);
  }, [value]);

  useEffect(() => {
    const query = text.trim();
    if (!typed.current || query.length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const found = (await searchPlaces(query, controller.signal)).places;
        setPlaces(found);
        setActive(0);
        setOpen(true);
        setStatus(found.length ? "" : "No US places match. Try a city and state.");
      } catch {
        if (!controller.signal.aborted) setStatus("Place search isn't responding. Try again.");
      }
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text]);

  function pick(place: Place) {
    typed.current = false;
    setText(place.label);
    setOpen(false);
    setStatus("");
    onChange(place);
  }

  function handleKey(event: React.KeyboardEvent) {
    if (!open || places.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((active + step + places.length) % places.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      pick(places[active]!);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  const message = error ?? status;
  const showList = open && places.length > 0;
  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-activedescendant={showList ? `${id}-${active}` : undefined}
        aria-autocomplete="list"
        aria-invalid={Boolean(error)}
        aria-describedby={message ? `${id}-message` : undefined}
        autoComplete="off"
        placeholder="City or address"
        value={text}
        onChange={(event) => {
          typed.current = true;
          setText(event.target.value);
          setStatus("");
          if (value) onChange(null);
        }}
        onKeyDown={handleKey}
        onBlur={() => setOpen(false)}
      />
      {showList && (
        <ul id={`${id}-list`} role="listbox" aria-label={`${label} suggestions`}>
          {places.map((place, i) => (
            <li
              key={`${place.lat},${place.lon}`}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              // Mouse down runs before blur, which would close the list first.
              onMouseDown={(event) => {
                event.preventDefault();
                pick(place);
              }}
              onMouseEnter={() => setActive(i)}
            >
              {place.label}
            </li>
          ))}
        </ul>
      )}
      {message && (
        <p id={`${id}-message`} className={error ? "message error" : "message"}>
          {message}
        </p>
      )}
    </div>
  );
}
