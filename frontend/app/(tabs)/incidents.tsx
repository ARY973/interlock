import { useState } from 'react';
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native';

import { HoldCard } from '../../components/HoldCard';
import { Notice } from '../../components/Notice';
import { OperatorKey } from '../../components/OperatorKey';
import { ScreenHeader } from '../../components/ScreenHeader';
import { VerdictBadge } from '../../components/VerdictBadge';
import { usePolling } from '../../hooks/usePolling';
import { useOperatorKey } from '../../hooks/useOperatorKey';
import {
  decideHold,
  fetchHolds,
  fetchIncidents,
  resolveIncident,
  selectPendingHolds,
  useAppDispatch,
  useAppSelector,
} from '../../store';
import { color, font, radius, space, type, verdictColor } from '../../theme';
import type { Verdict } from '../../store/types';

/** How a verdict reads at the top of a queue entry. */
const verdictVerb: Record<Verdict, string> = {
  allowed: 'Allowed by',
  flagged: 'Flagged by',
  held: 'Held by',
  blocked: 'Stopped by',
};

/**
 * The review queue.
 *
 * Two kinds of thing arrive here and they are not the same kind. A held
 * action is a live agent blocked on a person, so it is pinned at the top and
 * carries buttons that release it. Everything else is a record of something
 * that already happened, which needs reading rather than deciding.
 */
export default function IncidentsScreen() {
  const dispatch = useAppDispatch();
  const { canWrite } = useOperatorKey();
  usePolling(() => {
    dispatch(fetchIncidents());
    dispatch(fetchHolds('pending_holds=true'));
  }, 2000);

  const incidents = useAppSelector((s) => s.incidents.data);
  const holds = useAppSelector(selectPendingHolds);
  const error = useAppSelector((s) => s.incidents.error ?? s.holds.error);
  const loaded = useAppSelector((s) => s.incidents.loaded);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<number | null>(null);

  // A live hold is shown once, in the pinned section. Leaving its incident in
  // the list below would render it twice and let someone mark it reviewed
  // while the agent is still waiting on an answer.
  const liveHoldActionIds = new Set(holds.map((h) => h.id));
  const open = incidents.filter(
    (i) => i.status !== 'resolved' && !liveHoldActionIds.has(i.action.id)
  );
  const resolved = incidents.filter((i) => i.status === 'resolved');

  const decide = async (id: number, decision: 'approve' | 'deny', note: string) => {
    setProblem(null);
    setDeciding(id);
    const result = await dispatch(decideHold({ id, decision, note }));
    setDeciding(null);
    if (decideHold.rejected.match(result)) {
      setProblem(result.error.message ?? 'That decision was not recorded.');
      return;
    }
    dispatch(fetchHolds('pending_holds=true'));
    dispatch(fetchIncidents());
  };

  const resolve = async (id: number) => {
    setProblem(null);
    const result = await dispatch(
      resolveIncident({ id, status: 'resolved', note: notes[id] ?? '' })
    );
    if (resolveIncident.rejected.match(result)) {
      setProblem(result.error.message ?? 'That incident was not updated.');
      return;
    }
    dispatch(fetchIncidents());
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.panel }}>
      <ScreenHeader
        title="Review"
        note={
          holds.length > 0
            ? `${holds.length} ${holds.length === 1 ? 'agent is' : 'agents are'} waiting on you`
            : `${open.length} ${open.length === 1 ? 'action needs' : 'actions need'} a decision`
        }
      />
      <View style={{ paddingHorizontal: space.lg, paddingBottom: space.sm }}>
        <OperatorKey />
      </View>
      {problem ? <Notice message={problem} /> : null}
      {error ? <Notice message={error} /> : null}
      <ScrollView>
        {holds.map((hold) => (
          <HoldCard
            key={hold.id}
            hold={hold}
            busy={deciding === hold.id}
            canWrite={canWrite}
            onDecide={(decision, note) => decide(hold.id, decision, note)}
          />
        ))}

        {open.map((incident) => (
          <View
            key={incident.id}
            style={{
              borderBottomWidth: 1,
              borderBottomColor: color.line,
              borderLeftWidth: 3,
              borderLeftColor: verdictColor[incident.action.verdict],
              padding: space.lg,
            }}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' }}>
              <Text style={{ ...type.machine, color: color.text, marginRight: space.sm }}>
                {incident.action.tool_name}
              </Text>
              <VerdictBadge verdict={incident.action.verdict} />
              <Text style={{ ...type.label, color: color.muted, marginLeft: space.sm }}>
                {incident.action.agent_name}
              </Text>
            </View>

            <Text style={{ ...type.small, color: verdictColor[incident.action.verdict], marginTop: space.xs }}>
              {incident.action.policy_name
                ? `${verdictVerb[incident.action.verdict]} ${incident.action.policy_name}`
                : 'No policy recorded'}
            </Text>

            {incident.action.effective_hold_state === 'expired' ? (
              <Text style={{ ...type.small, color: color.hold, marginTop: space.xs }}>
                Nobody answered in time — the agent was told no and moved on.
              </Text>
            ) : null}

            {incident.action.reasoning ? (
              <Text style={{ ...type.body, color: color.muted, marginTop: space.sm }}>
                The agent said: {incident.action.reasoning}
              </Text>
            ) : null}

            <Text style={{ ...type.machineSmall, color: color.faint, marginTop: space.xs }}>
              {JSON.stringify(incident.action.arguments)}
            </Text>

            <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.md, flexWrap: 'wrap' }}>
              <TextInput
                value={notes[incident.id] ?? ''}
                onChangeText={(text) => setNotes((n) => ({ ...n, [incident.id]: text }))}
                placeholder="What did you decide, and why?"
                placeholderTextColor={color.faint}
                style={{
                  flex: 1,
                  minWidth: 220,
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
                }}
              />
              <Pressable
                onPress={() => resolve(incident.id)}
                style={({ pressed }) => ({
                  paddingHorizontal: space.lg,
                  paddingVertical: space.sm,
                  borderRadius: radius.tight,
                  backgroundColor: color.text,
                  opacity: pressed ? 0.8 : 1,
                })}
              >
                <Text style={{ ...type.body, fontWeight: '600', color: color.panel }}>
                  Mark reviewed
                </Text>
              </Pressable>
            </View>
          </View>
        ))}

        {loaded && open.length === 0 && holds.length === 0 ? (
          <View style={{ padding: space.xl }}>
            <Text style={{ ...type.body, color: color.text }}>Nothing needs a decision.</Text>
            <Text style={{ ...type.label, color: color.muted, marginTop: space.xs }}>
              Flagged and stopped actions arrive here as they happen.
            </Text>
          </View>
        ) : null}

        {resolved.length > 0 ? (
          <View style={{ padding: space.lg, borderTopWidth: 1, borderTopColor: color.line }}>
            <Text style={{ ...type.label, color: color.faint }}>
              {resolved.length} already reviewed
            </Text>
          </View>
        ) : null}
      </ScrollView>
    </View>
  );
}
