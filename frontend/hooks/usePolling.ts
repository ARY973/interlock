import { useEffect, useRef } from 'react';

import { POLL_INTERVAL_MS } from '../store/api-config';

/**
 * Re-read the API on an interval.
 *
 * Polling rather than websockets is a deliberate trade: Channels would mean an
 * ASGI service and a second runtime on the host, and at this cadence nobody
 * can tell the difference. The honest version of this choice belongs in the
 * README, not hidden in a comment.
 */
export function usePolling(run: () => void, intervalMs: number = POLL_INTERVAL_MS) {
  const latest = useRef(run);
  latest.current = run;

  useEffect(() => {
    latest.current();
    const timer = setInterval(() => latest.current(), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
}
