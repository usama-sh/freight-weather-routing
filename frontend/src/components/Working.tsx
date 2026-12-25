import { useEffect, useState } from "react";

const SLOW_AFTER_MS = 12_000;

export function Working() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="working">
      {slow
        ? "Still working. The free server sleeps when idle and can take a minute to wake up."
        : "Finding three routes and the weather on arrival…"}
    </p>
  );
}
