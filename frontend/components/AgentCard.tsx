import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { StatusDot } from './StatusDot';
import { color, radius, space, type } from '../theme';
import type { Agent } from '../store/types';

/**
 * One cell of the agent band.
 *
 * Not a floating card — a division of a panel, separated from its neighbours
 * by a hairline. The halt control sits here because this is where a person
 * looks when they want to stop something.
 */
export function AgentCard({
  agent,
  onToggleHalt,
  actionCount,
}: {
  agent: Agent;
  onToggleHalt?: (agent: Agent) => void;
  actionCount?: number;
}) {
  const halted = agent.status === 'halted';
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
        <StatusDot status={agent.status} />
        <Text style={{ ...type.heading, color: color.text, marginLeft: space.sm }}>
          {agent.name}
        </Text>
      </View>

      <Text
        style={{ ...type.small, color: halted ? color.stop : color.muted, marginTop: space.xs }}
        numberOfLines={2}
      >
        {halted
          ? 'Halted — taking no further actions'
          : agent.current_goal ?? 'Waiting for work'}
      </Text>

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
