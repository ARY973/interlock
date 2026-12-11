import { useState } from 'react';
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native';

import { Notice } from '../../components/Notice';
import { ScreenHeader } from '../../components/ScreenHeader';
import { VerdictBadge } from '../../components/VerdictBadge';
import { usePolling } from '../../hooks/usePolling';
import {
  fetchIncidents,
  resolveIncident,
  useAppDispatch,
  useAppSelector,
} from '../../store';
import { color, font, radius, space, type, verdictColor } from '../../theme';

/**
 * The review queue.
 *
 * Only flagged and stopped actions arrive here, which is the point: an
 * operator should have a short list of things that need a decision, not a
 * firehose to sift.
 */
export default function IncidentsScreen() {
  const dispatch = useAppDispatch();
  usePolling(() => dispatch(fetchIncidents()), 2000);

  const incidents = useAppSelector((s) => s.incidents.data);
  const error = useAppSelector((s) => s.incidents.error);
  const loaded = useAppSelector((s) => s.incidents.loaded);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [problem, setProblem] = useState<string | null>(null);

  const open = incidents.filter((i) => i.status !== 'resolved');
  const resolved = incidents.filter((i) => i.status === 'resolved');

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
        note={`${open.length} ${open.length === 1 ? 'action needs' : 'actions need'} a decision`}
      />
      {problem ? <Notice message={problem} /> : null}
      {error ? <Notice message={error} /> : null}
      <ScrollView>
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
                ? `${incident.action.verdict === 'blocked' ? 'Stopped' : 'Flagged'} by ${incident.action.policy_name}`
                : 'No policy recorded'}
            </Text>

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

        {loaded && open.length === 0 ? (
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
