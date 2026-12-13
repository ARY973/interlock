import { useEffect, useRef } from 'react';
import { Animated, Text, View } from 'react-native';

import { useReducedMotion } from '../hooks/useReducedMotion';
import { color, font, space, type, verdictColor, verdictWash } from '../theme';
import type { Action } from '../store/types';

function clockTime(iso: string): string {
  const d = new Date(iso);
  return [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
}

/** Machine values stay machine-shaped; this is what the agent actually sent. */
function summariseArguments(args: Record<string, unknown>): string {
  const entries = Object.entries(args ?? {});
  if (entries.length === 0) return '—';
  return entries
    .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join('  ');
}

/**
 * Where a held action stands, in words.
 *
 * `approved, not executed` is the one that earns its place: the runner can
 * stop waiting before a decision lands, and an approved action that never ran
 * would otherwise be indistinguishable from one that did.
 */
function holdNote(action: Action): string | null {
  switch (action.hold_state) {
    case 'pending':
      return action.effective_hold_state === 'expired'
        ? 'expired without an answer'
        : 'waiting for a decision';
    case 'approved':
      return action.executed_at ? 'approved' : 'approved, not executed';
    case 'denied':
      return 'denied';
    case 'expired':
      return 'expired without an answer';
    default:
      return null;
  }
}

/**
 * One line of the stream.
 *
 * Three things are deliberate here. An allowed row is almost untinted, so the
 * eye lands on the one that was stopped without anything being enlarged.
 * A refused row is the only kind that takes a second line, because it is the
 * only kind with something more to say — which rule refused it. And an action
 * still in flight renders dimmed rather than being hidden, because the check
 * endpoint writes the row before the tool runs, so an un-executed row is an
 * honest state rather than a loading artefact.
 */
export function ActionRow({ action, isNewest }: { action: Action; isNewest?: boolean }) {
  const flash = useRef(new Animated.Value(0)).current;
  const reducedMotion = useReducedMotion();
  // A held action has no result either, but it is not running — it is waiting,
  // which holdNote says in words. Dimming it would read as in-flight.
  const inFlight =
    action.result === null && action.verdict !== 'blocked' && action.verdict !== 'held';
  const note = holdNote(action);

  // Ordinary work is quiet. An allowed action is the normal case, not an
  // achievement, so it gets no lamp at all — an unlit hairline, dimmer text
  // and less height. That is what leaves the stopped and held rows as the
  // only things on screen with colour, which is the whole point of an
  // annunciator panel and was being undone by giving every row a green bar.
  const quiet = action.verdict === 'allowed';

  useEffect(() => {
    if (!isNewest || reducedMotion) return;
    flash.setValue(1);
    Animated.timing(flash, { toValue: 0, duration: 1100, useNativeDriver: false }).start();
  }, [action.id, isNewest, reducedMotion, flash]);

  return (
    <View
      style={{
        flexDirection: 'row',
        borderBottomWidth: 1,
        borderBottomColor: color.line,
        backgroundColor: verdictWash[action.verdict],
        opacity: inFlight ? 0.55 : 1,
      }}
    >
      {/* Edge bar: the lamp for this row. It flashes once as the row arrives. */}
      <View
        style={{
          width: 3,
          backgroundColor: quiet ? color.line : verdictColor[action.verdict],
        }}
      />
      <Animated.View
        style={{
          width: 3,
          marginLeft: -3,
          backgroundColor: color.text,
          opacity: flash,
        }}
      />

      <View
        style={{
          flex: 1,
          paddingVertical: quiet ? 5 : space.md,
          paddingHorizontal: space.md,
        }}
      >
        <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' }}>
          <Text style={{ ...type.machineSmall, color: color.faint, width: 62 }}>
            {clockTime(action.created_at)}
          </Text>
          <Text
            style={{ ...type.label, color: quiet ? color.faint : color.muted, width: 104 }}
            numberOfLines={1}
          >
            {action.agent_name}
          </Text>
          <Text
            style={{
              ...(quiet ? type.machineSmall : type.machine),
              color: quiet ? color.muted : color.text,
              marginRight: space.md,
            }}
          >
            {action.tool_name}
          </Text>
          <Text
            style={{ ...type.machineSmall, color: color.faint, flexShrink: 1 }}
            numberOfLines={1}
          >
            {summariseArguments(action.arguments)}
          </Text>
          {inFlight ? (
            <Text style={{ ...type.small, color: color.faint, marginLeft: space.sm }}>
              running
            </Text>
          ) : null}
        </View>

        {action.verdict !== 'allowed' && action.policy_name ? (
          <Text
            style={{
              ...type.small,
              color: verdictColor[action.verdict],
              marginTop: 3,
              fontFamily: font.sans,
            }}
          >
            {action.verdict === 'blocked'
              ? 'Stopped by '
              : action.verdict === 'held'
                ? 'Held by '
                : 'Flagged by '}
            {action.policy_name}
            {action.verdict === 'blocked' ? ' — this never ran' : ''}
          </Text>
        ) : null}

        {note ? (
          <Text
            style={{
              ...type.small,
              color: color.hold,
              marginTop: 3,
              fontFamily: font.sans,
            }}
          >
            {note}
          </Text>
        ) : null}
      </View>
    </View>
  );
}
