import { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { color, font, radius, space, type } from '../theme';
import type { Action } from '../store/types';

/** "4:32 left", or nothing once there is no deadline to show. */
function timeLeft(expiresAt: string | null): string | null {
  if (!expiresAt) return null;
  const seconds = Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000);
  if (seconds <= 0) return 'expired';
  if (seconds < 60) return 'under a minute left';
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, '0')} left`;
}

function Button({
  label,
  tone,
  filled,
  disabled,
  onPress,
}: {
  label: string;
  tone: string;
  filled?: boolean;
  disabled?: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      disabled={disabled}
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({
        paddingHorizontal: space.lg,
        paddingVertical: space.sm,
        borderRadius: radius.tight,
        borderWidth: 1,
        borderColor: disabled ? color.line : tone,
        backgroundColor: filled && !disabled ? tone : 'transparent',
        opacity: pressed ? 0.8 : 1,
        marginRight: space.md,
      })}
    >
      <Text
        style={{
          ...type.body,
          fontWeight: '600',
          color: disabled ? color.faint : filled ? color.panel : tone,
        }}
      >
        {label}
      </Text>
    </Pressable>
  );
}

/**
 * One action, stopped, waiting for a person.
 *
 * This is the only place in the console where the agent is genuinely blocked
 * on a human being, so it is the loudest thing on the screen: the hold lamp
 * lit, the agent's own stated reason quoted, and the two buttons that release
 * it. Everything the operator needs to decide is on the card — they should
 * never have to go and look something up to answer it.
 */
export function HoldCard({
  hold,
  onDecide,
  busy,
  canWrite,
}: {
  hold: Action;
  onDecide: (decision: 'approve' | 'deny', note: string) => void;
  busy: boolean;
  canWrite: boolean;
}) {
  const [note, setNote] = useState('');
  const remaining = timeLeft(hold.hold_expires_at);

  return (
    <View
      style={{
        borderBottomWidth: 1,
        borderBottomColor: color.line,
        borderLeftWidth: 3,
        borderLeftColor: color.hold,
        backgroundColor: color.holdWash,
        padding: space.lg,
      }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' }}>
        <Text style={{ ...type.machine, color: color.text, marginRight: space.md }}>
          {hold.tool_name}
        </Text>
        <Text style={{ ...type.label, color: color.muted, marginRight: space.md }}>
          {hold.agent_name} is waiting
        </Text>
        {remaining ? (
          <Text style={{ ...type.small, color: color.hold }}>{remaining}</Text>
        ) : null}
      </View>

      {hold.policy_name ? (
        <Text style={{ ...type.small, color: color.hold, marginTop: space.xs }}>
          Held by {hold.policy_name}
        </Text>
      ) : null}

      {hold.reasoning ? (
        <Text style={{ ...type.body, color: color.text, marginTop: space.sm, maxWidth: 760 }}>
          The agent said: {hold.reasoning}
        </Text>
      ) : null}

      <Text style={{ ...type.machineSmall, color: color.faint, marginTop: space.xs }}>
        {JSON.stringify(hold.arguments)}
      </Text>

      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          marginTop: space.md,
          flexWrap: 'wrap',
        }}
      >
        <TextInput
          value={note}
          onChangeText={setNote}
          placeholder="Why? (optional — the agent is told what you say)"
          placeholderTextColor={color.faint}
          editable={canWrite && !busy}
          style={{
            flex: 1,
            minWidth: 240,
            fontFamily: font.sans,
            fontSize: 13,
            color: color.text,
            backgroundColor: color.sunken,
            borderWidth: 1,
            borderColor: color.line,
            borderRadius: radius.tight,
            paddingHorizontal: space.sm,
            paddingVertical: space.sm,
            marginRight: space.md,
            marginBottom: space.sm,
          }}
        />
        <View style={{ flexDirection: 'row', marginBottom: space.sm }}>
          <Button
            label="Approve"
            tone={color.hold}
            filled
            disabled={!canWrite || busy}
            onPress={() => onDecide('approve', note)}
          />
          <Button
            label="Deny"
            tone={color.stop}
            disabled={!canWrite || busy}
            onPress={() => onDecide('deny', note)}
          />
        </View>
      </View>

      {!canWrite ? (
        <Text style={{ ...type.small, color: color.faint }}>
          Enter the operator key above to approve or deny.
        </Text>
      ) : null}
    </View>
  );
}
