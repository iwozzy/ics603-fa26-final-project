import { useCallback, useEffect, useState } from 'react';

/**
 * When the loading indicator may go: at once on failure; once loaded, after `expected`
 * photos have settled or `capMs` after loading, whichever comes first.
 */
export function useReveal(state: 'loading' | 'failed' | 'loaded', expected: number, capMs = 700): { revealed: boolean; settle(): void } {
  const [settled, setSettled] = useState(0);
  const [capped, setCapped] = useState(false);
  useEffect(() => {
    if (state !== 'loaded') return;
    const timer = setTimeout(() => { setCapped(true); }, capMs);
    return () => { clearTimeout(timer); };
  }, [state, capMs]);
  const settle = useCallback(() => { setSettled(count => count + 1); }, []);
  const revealed = state === 'failed' || (state === 'loaded' && (capped || settled >= expected));
  return { revealed, settle };
}
