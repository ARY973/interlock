import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { StatusDot } from './StatusDot';
import { actionPhrase } from './actionPhrase';
import { color, radius, space, type } from '../theme';
import type { Action, Agent } from '../store/types';

/**
 * One cell of the agent band.
 *
 * Not a floating card — a division of a panel, separated from its neighbours
 * by a hairline. The halt control sits here because this is where a person
 * looks when they want to stop something.
 */
/**
 * How long without a heartbeat before "working" stops being believable.
 *
 * The runner beats on every tick, which is about every five seconds across
 * the fleet. Three agents means roughly fifteen seconds between an
 * individual agent's beats, so this allows for a slow tick and then says so.
 */
const HEARTBEAT_STALE_MS = 45_000;

function heartbeatIsStale(agent: Agent): boolean {
  if (agent.status !== 'working' || !agent.last_heartbeat_at) return false;
  return Date.now() - new Date(agent.last_heartbeat_at).getTime() > HEARTBEAT_STALE_MS;
}

export function AgentCard({
  agent,
  onToggleHalt,
  actionCount,
  waiting,
  lastAction,
}: {
  agent: Agent;
  onToggleHalt?: (agent: Agent) => void;
  actionCount?: number;
  /** This agent has an action waiting on a human. It is stopped, not working. */
  waiting?: boolean;
  lastAction?: Action;
}) {
  const halted = agent.status === 'halted';
  // A dashboard that says "working" about a process that died is worse than
  // one that says nothing. The server records the heartbeat for exactly this.
  const stale = heartbeatIsStale(agent);
  // Tracked by hand: this RN version's Pressable state has no `focused`,
  // and keyboard focus must stay visible.
  const [focused, setFocused] = useState(false);

  return (
    <View
      style={{
        flex: 1,
        minWidth: 190,
        paddingVertical: space.md,
        paddingHorizontal: space.lg,
        borderRightWidth: 1,
        borderRightColor: color.line,
      }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center' }}>
        {/*
          A waiting agent is stopped, not working, so its lamp is the hold
          colour and it does not breathe. Showing a green pulsing lamp while
          the card above it says the agent is waiting on you is the screen
          contradicting itself.
        */}
        <StatusDot
          status={stale ? 'idle' : agent.status}
          tone={waiting && !halted ? color.hold : undefined}
          still={waiting}
        />
        <Text style={{ ...type.heading, color: color.text, marginLeft: space.sm }}>
          {agent.name}
        </Text>
      </View>

      <Text
        style={{
          ...type.small,
          color: halted
            ? color.stop
            : waiting
              ? color.hold
              : stale
                ? color.caution
                : color.muted,
          marginTop: space.xs,
        }}
        numberOfLines={2}
      >
        {halted
          ? 'Halted — taking no further actions'
          : waiting
            ? 'Stopped — waiting for you to decide'
            : stale
              ? 'No heartbeat — the runner has stopped'
              : agent.current_goal ?? 'Waiting for work'}
      </Text>

      {/* What it just did, in words. The feed has the machine detail. */}
      {lastAction && !halted ? (
        <Text style={{ ...type.small, color: color.faint, marginTop: 3 }} numberOfLines={1}>
          {waiting ? 'It wants to be ' : 'Last: '}
          {actionPhrase(lastAction)}
        </Text>
      ) : null}

      <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.sm }}>
        {typeof actionCount === 'number' ? (
          <Text style={{ ...type.machineSmall, color: color.faint, marginRight: space.md }}>
            {actionCount} actions
          </Text>
        ) : null}

        {onToggleHalt ? (
          <Pressable
            onPress={() => onToggleHalt(agent)}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            accessibilityRole="button"
            accessibilityLabel={halted ? `Resume ${agent.name}` : `Halt ${agent.name}`}
            style={({ pressed }) => ({
              paddingHorizontal: space.sm,
              paddingVertical: 3,
              borderRadius: radius.tight,
              borderWidth: 1,
              borderColor: focused ? color.text : halted ? color.clear : color.lineBright,
              opacity: pressed ? 0.6 : 1,
            })}
          >
            <Text style={{ ...type.small, color: halted ? color.clear : color.muted }}>
              {halted ? 'Resume' : 'Halt'}
            </Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}
