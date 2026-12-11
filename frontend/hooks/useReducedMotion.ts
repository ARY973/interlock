import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

/** Respect the viewer's motion preference before animating anything. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled().then((value) => {
      if (active) setReduced(value);
    });
    const listener = AccessibilityInfo.addEventListener(
      'reduceMotionChanged',
      setReduced
    );
    return () => {
      active = false;
      listener?.remove?.();
    };
  }, []);

  return reduced;
}
