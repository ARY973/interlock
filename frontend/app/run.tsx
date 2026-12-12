import { useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';
import { ScrollView, Text, View } from 'react-native';

import { VerdictBadge } from '../components/VerdictBadge';
import { usePolling } from '../hooks/usePolling';
import { fetchRunDetail, useAppDispatch, useAppSelector } from '../store';
import { color, space, type, verdictColor } from '../theme';

/**
 * The run chain.
 *
 * A query parameter rather than a path segment, deliberately. An expo-router
 * dynamic route compiles to a chunk whose FILENAME contains square brackets
 * ("[id]-<hash>.js"), and EAS Hosting will not serve that file — it 404s, the
 * single-page fallback returns index.html, and the browser tries to parse
 * HTML as JavaScript. The page renders blank in production while working
 * perfectly in development.
 *
 * This screen answers the question the dashboard cannot: not just what an
 * agent did, but what it was thinking when it decided to. Sequence numbering
 * is used here because the content genuinely is a sequence — each step was
 * chosen in light of the one before it.
 */
export default function RunDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const dispatch = useAppDispatch();
  const run = useAppSelector((s) => s.runDetail.data);
  const error = useAppSelector((s) => s.runDetail.error);

  // Polled, not fetched once: the demo keeps a chain open on a run that is
  // still going, and a frozen chain would undercut the point.
  usePolling(
    useCallback(() => {
      if (id) dispatch(fetchRunDetail(Number(id)));
    }, [id, dispatch]),
    2500
  );

  if (error) {
    return (
      <View style={{ flex: 1, backgroundColor: color.panel, padding: space.xl }}>
        <Text style={{ ...type.body, color: color.stop }}>{error}</Text>
      </View>
    );
  }

  if (!run || String(run.id) !== String(id)) {
    return (
      <View style={{ flex: 1, backgroundColor: color.panel, padding: space.xl }}>
        <Text style={{ ...type.body, color: color.muted }}>Loading run {id}…</Text>
      </View>
    );
  }

  return (
    <ScrollView style={{ flex: 1, backgroundColor: color.panel }}>
      <View
        style={{
          padding: space.lg,
          borderBottomWidth: 1,
          borderBottomColor: color.line,
        }}
      >
        <Text style={{ ...type.display, color: color.text }}>{run.agent_name}</Text>
        <Text style={{ ...type.body, color: color.muted, marginTop: 2, maxWidth: 680 }}>
          {run.goal}
        </Text>
        <View style={{ flexDirection: 'row', marginTop: space.sm }}>
          <Text style={{ ...type.machineSmall, color: color.faint, marginRight: space.lg }}>
            run {run.id}
          </Text>
          <Text style={{ ...type.machineSmall, color: color.faint, marginRight: space.lg }}>
            {run.status}
          </Text>
          <Text style={{ ...type.machineSmall, color: color.faint }}>
            {run.action_count} actions
          </Text>
        </View>
      </View>

      {(run.actions ?? []).map((action) => (
        <View
          key={action.id}
          style={{
            flexDirection: 'row',
            borderBottomWidth: 1,
            borderBottomColor: color.line,
          }}
        >
          <View
            style={{
              width: 34,
              alignItems: 'center',
              paddingTop: space.md,
              borderRightWidth: 1,
              borderRightColor: color.line,
            }}
          >
            <Text style={{ ...type.machineSmall, color: color.faint }}>{action.sequence}</Text>
          </View>

          <View style={{ flex: 1, padding: space.md }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' }}>
              <Text style={{ ...type.machine, color: color.text, marginRight: space.sm }}>
                {action.tool_name}
              </Text>
              <VerdictBadge verdict={action.verdict} />
              {action.latency_ms !== null ? (
                <Text style={{ ...type.machineSmall, color: color.faint, marginLeft: space.sm }}>
                  {action.latency_ms}ms
                </Text>
              ) : null}
            </View>

            {action.reasoning ? (
              <Text style={{ ...type.body, color: color.muted, marginTop: space.xs, maxWidth: 680 }}>
                {action.reasoning}
              </Text>
            ) : null}

            <Text style={{ ...type.machineSmall, color: color.faint, marginTop: space.xs }}>
              {JSON.stringify(action.arguments)}
            </Text>

            {action.verdict === 'blocked' ? (
              <Text style={{ ...type.small, color: verdictColor.blocked, marginTop: space.xs, maxWidth: 680 }}>
                Stopped by {action.policy_name} — this never ran, and the refusal
                was handed back to the agent.
              </Text>
            ) : action.result ? (
              <Text style={{ ...type.machineSmall, color: color.clear, marginTop: space.xs }}>
                {action.result.length > 180 ? action.result.slice(0, 180) + '…' : action.result}
              </Text>
            ) : null}
          </View>
        </View>
      ))}
    </ScrollView>
  );
}
