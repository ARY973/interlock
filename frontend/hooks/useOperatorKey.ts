import { useSyncExternalStore } from 'react';

import { getOperatorKey, setOperatorKey } from '../store/api-config';

/**
 * Whether this browser can make changes, and how to change that.
 *
 * Shared state, deliberately. This was `useState` inside each caller, which
 * gave every component its own copy initialised once from localStorage — so
 * typing the key updated the key box's copy and nothing else. The box said
 * "key accepted" while Approve, Deny and every other write control stayed
 * disabled, with no way to fix it short of reloading the page. React does not
 * re-run a useState initialiser, and the tabs stay mounted, so nothing short
 * of a reload ever would.
 *
 * One module-level value and a subscriber set is the smallest thing that
 * fixes it: every mounted consumer re-renders when the key changes.
 */
let current: string | null = null;
const listeners = new Set<() => void>();

function snapshot(): string {
  // Read through on first use rather than at module load, because localStorage
  // throws in a private window and at prerender time.
  if (current === null) current = getOperatorKey();
  return current;
}

/** Prerender has no browser storage, so the page renders locked and hydrates. */
function serverSnapshot(): string {
  return '';
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function publish(value: string): void {
  current = value;
  setOperatorKey(value);
  listeners.forEach((listener) => listener());
}

export function useOperatorKey() {
  const key = useSyncExternalStore(subscribe, snapshot, serverSnapshot);

  return {
    key,
    canWrite: key.length > 0,
    save: (value: string) => publish(value.trim()),
    clear: () => publish(''),
  };
}
