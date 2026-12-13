import { useEffect, useRef } from 'react';
import { Animated, View } from 'react-native';

import { useReducedMotion } from '../hooks/useReducedMotion';
import { statusColor } from '../theme';
import type { AgentStatus } from '../store/types';

/**
 * An indicator lamp.
 *
 * A working agent's lamp breathes slowly; idle and halted sit still. This is
 * one of only two moving things in the interface, and it earns it: "is
 * anything actually happening right now" is the first question a person asks
 * of this screen.
 */
export function StatusDot({
  status,
  size = 8,
  tone,
  still,
}: {
  status: AgentStatus;
  size?: number;
  /** Overrides the lamp colour for a state the agent's status cannot express. */
  tone?: string;
  /** Hold the lamp steady even when the agent reads as working. */
  still?: boolean;
}) {
  const pulse = useRef(new Animated.Value(1)).current;
  const reducedMotion = useReducedMotion();
  const animate = status === 'working' && !reducedMotion && !still;

  useEffect(() => {
    if (!animate) {
      pulse.setValue(1);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 0.35, duration: 900, useNativeDriver: false }),
        Animated.timing(pulse, { toValue: 1, duration: 900, useNativeDriver: false }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [animate, pulse]);

  return (
    <Animated.View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        backgroundColor: tone ?? statusColor[status],
        opacity: animate ? pulse : 1,
      }}
    />
  );
}
