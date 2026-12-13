import { useMemo, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';

import { ActionRow } from '../../components/ActionRow';
import { Notice } from '../../components/Notice';
import { OperatorKey } from '../../components/OperatorKey';
import { useOperatorKey } from '../../hooks/useOperatorKey';
import { AgentCard } from '../../components/AgentCard';
import { StatTile } from '../../components/StatTile';
import { usePolling } from '../../hooks/usePolling';
import {
  fetchActions,
  fetchHolds,
  fetchAgents,
  fetchMessages,
  fetchStats,
  selectPendingHolds,
  setAgentStatus,
  useAppDispatch,
  useAppSelector,
} from '../../store';
import { color, space, type } from '../../theme';
import type { Action, Agent, AgentMessage } from '../../store/types';

/**
 * A delegation, inline in the stream so a handoff reads as a handoff.
 *
 * Deliberately quieter than an action row and quieter still than a refusal:
 * one agent passing work to another is context, not an alarm, and it must not
 * out-shout the thing that was stopped.
 */
function MessageRow({ message }: { message: AgentMessage }) {
  return (
    <View
      style={{
        flexDirection: 'row',
        borderBottomWidth: 1,
        borderBottomColor: color.line,
      }}
    >
      <View style={{ width: 3, backgroundColor: 'transparent' }} />
      <View
        style={{
          flex: 1,
          paddingVertical: space.sm,
          paddingHorizontal: space.md,
          flexDirection: 'row',
          flexWrap: 'wrap',
          alignItems: 'baseline',
        }}
      >
        <Text style={{ ...type.small, color: color.faint, width: 62 }}>handoff</Text>
        <Text style={{ ...type.label, color: color.muted, marginRight: space.sm }}>
          {message.from_agent_name} to {message.to_agent_name}
        </Text>
        <Text
          style={{ ...type.small, color: color.faint, flexShrink: 1 }}
          numberOfLines={1}
        >
          {message.content}
        </Text>
      </View>
    </View>
  );
}

type StreamItem =
  | { kind: 'action'; at: string; action: Action }
  | { kind: 'message'; at: string; message: AgentMessage };

export default function LiveScreen() {
  const dispatch = useAppDispatch();
  const { canWrite } = useOperatorKey();
  const [writeError, setWriteError] = useState<string | null>(null);

  usePolling(() => {
    dispatch(fetchAgents());
    dispatch(fetchActions('limit=60'));
    dispatch(fetchMessages());
    dispatch(fetchStats());
    dispatch(fetchHolds('pending_holds=true'));
  });

  const agents = useAppSelector((s) => s.agents.data);
  const actions = useAppSelector((s) => s.actions.data);
  const messages = useAppSelector((s) => s.messages.data);
  const stats = useAppSelector((s) => s.stats.data);
  const holds = useAppSelector(selectPendingHolds);
  const error = useAppSelector((s) => s.actions.error ?? s.stats.error);
  const loaded = useAppSelector((s) => s.actions.loaded);

  const stream = useMemo<StreamItem[]>(() => {
    const items: StreamItem[] = [
      ...actions.map((a) => ({ kind: 'action' as const, at: a.created_at, action: a })),
      ...messages.map((m) => ({ kind: 'message' as const, at: m.created_at, message: m })),
    ];
    return items.sort((a, b) => b.at.localeCompare(a.at));
  }, [actions, messages]);

  const countsByAgent = useMemo(() => {
    const counts: Record<number, number> = {};
    for (const a of actions) counts[a.agent_id] = (counts[a.agent_id] ?? 0) + 1;
    return counts;
  }, [actions]);

  const toggleHalt = async (agent: Agent) => {
    setWriteError(null);
    const result = await dispatch(
      setAgentStatus({ id: agent.id, status: agent.status === 'halted' ? 'idle' : 'halted' })
    );
    // createAsyncThunk resolves on rejection too, so a failed halt would
    // otherwise look exactly like a successful one.
    if (setAgentStatus.rejected.match(result)) {
      setWriteError(result.error.message ?? 'Could not change that agent.');
    } else {
      dispatch(fetchAgents());
    }
  };

  const newestActionId = stream.find((i) => i.kind === 'action')?.kind === 'action'
    ? (stream.find((i) => i.kind === 'action') as { action: Action }).action.id
    : undefined;

  return (
    <View style={{ flex: 1, backgroundColor: color.panel }}>
      {/* The band: what is happening right now, at a glance. */}
      <View
        style={{
          paddingHorizontal: space.lg,
          paddingTop: space.lg,
          paddingBottom: space.md,
          borderBottomWidth: 1,
          borderBottomColor: color.line,
        }}
      >
        <Text style={{ ...type.display, color: color.text }}>Interlock</Text>
        <Text style={{ ...type.label, color: color.muted, marginTop: 2, maxWidth: 620 }}>
          Every action an agent takes is checked against policy before it runs.
        </Text>
        <OperatorKey />

        <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: space.lg }}>
          <StatTile value={stats.agents_working} label="working now" />
          <StatTile value={stats.actions_today} label="actions today" />
          <StatTile value={stats.flagged} label="flagged" tone={color.caution} />
          <StatTile value={stats.blocked} label="stopped" tone={color.stop} />
          <StatTile value={holds.length} label="awaiting you" tone={color.hold} />
          <StatTile value={stats.open_incidents} label="awaiting review" />
        </View>
      </View>

      {/*
        The one thing on this screen that is asking something of the person
        watching it. An agent is stopped mid-task and will stay stopped until
        someone answers, so this sits directly under the band rather than
        waiting to be found on the Review tab.
      */}
      {holds.length > 0 ? (
        <View
          style={{
            paddingVertical: space.sm,
            paddingHorizontal: space.lg,
            backgroundColor: color.holdWash,
            borderBottomWidth: 1,
            borderBottomColor: color.hold,
          }}
        >
          <Text style={{ ...type.body, color: color.hold, maxWidth: 820 }}>
            {holds.length === 1
              ? `${holds[0].agent_name} is waiting for you to approve ${holds[0].tool_name} — open Review to decide.`
              : `${holds.length} actions are waiting for you to approve — open Review to decide.`}
          </Text>
        </View>
      ) : null}

      <View
        style={{
          flexDirection: 'row',
          flexWrap: 'wrap',
          borderBottomWidth: 1,
          borderBottomColor: color.line,
          backgroundColor: color.raised,
        }}
      >
        {agents.map((agent) => (
          <AgentCard
            key={agent.id}
            agent={agent}
            actionCount={countsByAgent[agent.id]}
            onToggleHalt={canWrite ? toggleHalt : undefined}
          />
        ))}
        {agents.length === 0 ? (
          <View style={{ padding: space.lg }}>
            <Text style={{ ...type.body, color: color.muted }}>
              No agents registered yet. Start the runner to bring them up.
            </Text>
          </View>
        ) : null}
      </View>

      {writeError ? <Notice message={writeError} /> : null}
      {error ? <Notice message={error} /> : null}

      <ScrollView style={{ flex: 1 }}>
        {stream.map((item) =>
          item.kind === 'action' ? (
            <ActionRow
              key={`a${item.action.id}`}
              action={item.action}
              isNewest={item.action.id === newestActionId}
            />
          ) : (
            <MessageRow key={`m${item.message.id}`} message={item.message} />
          )
        )}

        {loaded && stream.length === 0 ? (
          <View style={{ padding: space.xl }}>
            <Text style={{ ...type.body, color: color.text }}>Nothing has happened yet.</Text>
            <Text style={{ ...type.label, color: color.muted, marginTop: space.xs }}>
              Start the runner and actions will appear here as the agents work.
            </Text>
          </View>
        ) : null}
      </ScrollView>
    </View>
  );
}
