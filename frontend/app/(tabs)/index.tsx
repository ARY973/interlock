import { useMemo, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';

import { ActionRow } from '../../components/ActionRow';
import { HoldCard } from '../../components/HoldCard';
import { Notice } from '../../components/Notice';
import { OperatorKey } from '../../components/OperatorKey';
import { useOperatorKey } from '../../hooks/useOperatorKey';
import { AgentCard } from '../../components/AgentCard';
import { StatTile } from '../../components/StatTile';
import { usePolling } from '../../hooks/usePolling';
import {
  decideHold,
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
  const [deciding, setDeciding] = useState<number | null>(null);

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

  // Which agents are stopped waiting on a person, and what each one last did.
  // Both are derived from data already on screen, so neither costs a request.
  const waitingAgentIds = useMemo(
    () => new Set(holds.map((h) => h.agent_id)),
    [holds]
  );

  const lastActionByAgent = useMemo(() => {
    const latest: Record<number, Action> = {};
    for (const a of actions) if (!latest[a.agent_id]) latest[a.agent_id] = a;
    return latest;
  }, [actions]);

  const countsByAgent = useMemo(() => {
    const counts: Record<number, number> = {};
    for (const a of actions) counts[a.agent_id] = (counts[a.agent_id] ?? 0) + 1;
    return counts;
  }, [actions]);

  const decide = async (id: number, decision: 'approve' | 'deny', note: string) => {
    setWriteError(null);
    setDeciding(id);
    const result = await dispatch(decideHold({ id, decision, note }));
    setDeciding(null);
    if (decideHold.rejected.match(result)) {
      setWriteError(result.error.message ?? 'That decision was not recorded.');
      return;
    }
    dispatch(fetchHolds('pending_holds=true'));
    dispatch(fetchActions('limit=60'));
  };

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
          {/*
            Three numbers, not six. "flagged", "awaiting review" and "actions
            today" were counting overlapping things in a row that read as
            noise — a person glancing at this needs to know who is working,
            what was stopped, and whether anything is waiting on them.
          */}
          <StatTile value={stats.agents_working} label="working now" />
          <StatTile value={stats.blocked} label="stopped" tone={color.stop} />
          <StatTile value={holds.length} label="awaiting you" tone={color.hold} />
        </View>
      </View>

      {/*
        The decision itself, not a pointer to where the decision lives.

        An agent is stopped mid-task and stays stopped until a person answers,
        so this takes real estate at the top of the screen people are already
        watching and pushes the feed down. Sending the operator to another tab
        to press the button was the step that made the whole thing feel like
        work.
      */}
      {holds.map((hold) => (
        <HoldCard
          key={hold.id}
          hold={hold}
          busy={deciding === hold.id}
          canWrite={canWrite}
          onDecide={(decision, note) => decide(hold.id, decision, note)}
        />
      ))}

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
            waiting={waitingAgentIds.has(agent.id)}
            lastAction={lastActionByAgent[agent.id]}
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
