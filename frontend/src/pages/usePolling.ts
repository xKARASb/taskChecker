import { useEffect, useRef } from "react";

export function usePolling(active: boolean, intervalMs: number, onTick: () => void): void {
  const onTickRef = useRef(onTick);
  onTickRef.current = onTick;

  useEffect(() => {
    if (!active) return undefined;
    const id = window.setInterval(() => {
      onTickRef.current();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [active, intervalMs]);
}
