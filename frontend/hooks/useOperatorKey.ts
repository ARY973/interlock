import { useCallback, useState } from 'react';

import { getOperatorKey, setOperatorKey } from '../store/api-config';

/** Whether this browser can make changes, and how to change that. */
export function useOperatorKey() {
  const [key, setKey] = useState<string>(() => getOperatorKey());

  const save = useCallback((value: string) => {
    setOperatorKey(value.trim());
    setKey(value.trim());
  }, []);

  return { key, canWrite: key.length > 0, save, clear: () => save('') };
}
