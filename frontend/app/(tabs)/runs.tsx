import { Link } from 'expo-router';
import { Pressable, ScrollView, Text, View } from 'react-native';

import { Notice } from '../../components/Notice';
import { ScreenHeader } from '../../components/ScreenHeader';
import { usePolling } from '../../hooks/usePolling';
import { fetchRuns, useAppDispatch, useAppSelector } from '../../store';
import { color, space, type } from '../../theme';
import type { RunStatus } from '../../store/types';

const statusTone: Record<RunStatus, string> = {
  running: color.clear,
  completed: color.muted,
  halted: color.stop,
  failed: color.caution,
};

export default function RunsScreen() {
  const dispatch = useAppDispatch();
  usePolling(() => dispatch(fetchRuns()), 3000);

  const runs = useAppSelector((s) => s.runs.data);
  const error = useAppSelector((s) => s.runs.error);
  const loaded = useAppSelector((s) => s.runs.loaded);

  return (
    <View style={{ flex: 1, backgroundColor: color.panel }}>
      <ScreenHeader
        title="Runs"
        note="one agent, one goal, every action it took on the way"
      />
      {error ? <Notice message={error} /> : null}
      <ScrollView>
        {runs.map((run) => (
          <Link
            key={run.id}
            href={{ pathname: '/run', params: { id: String(run.id) } }}
            asChild
          >
            <Pressable
              style={({ pressed }) => ({
                borderBottomWidth: 1,
                borderBottomColor: color.line,
                paddingVertical: space.md,
                paddingHorizontal: space.lg,
                backgroundColor: pressed ? color.raised : 'transparent',
              })}
            >
              <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                <Text style={{ ...type.machineSmall, color: color.faint, width: 44 }}>
                  #{run.id}
                </Text>
                <Text style={{ ...type.heading, color: color.text, width: 128 }} numberOfLines={1}>
                  {run.agent_name}
                </Text>
                <Text style={{ ...type.small, color: statusTone[run.status] }}>
                  {run.status}
                </Text>
                <Text style={{ ...type.machineSmall, color: color.faint, marginLeft: space.md }}>
                  {run.action_count} actions
                </Text>
              </View>
              <Text style={{ ...type.body, color: color.muted, marginTop: 3 }} numberOfLines={1}>
                {run.goal}
              </Text>
            </Pressable>
          </Link>
        ))}

        {loaded && runs.length === 0 ? (
          <View style={{ padding: space.xl }}>
            <Text style={{ ...type.body, color: color.text }}>No runs yet.</Text>
            <Text style={{ ...type.label, color: color.muted, marginTop: space.xs }}>
              A run opens as soon as an agent starts working towards a goal.
            </Text>
          </View>
        ) : null}
      </ScrollView>
    </View>
  );
}
