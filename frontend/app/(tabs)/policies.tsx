import { useState } from 'react';
import { Pressable, ScrollView, Switch, Text, View } from 'react-native';

import { PolicyForm } from '../../components/PolicyForm';
import { ScreenHeader } from '../../components/ScreenHeader';
import { usePolling } from '../../hooks/usePolling';
import {
  createPolicy,
  deletePolicy,
  fetchPolicies,
  updatePolicy,
  useAppDispatch,
  useAppSelector,
} from '../../store';
import { color, radius, space, type } from '../../theme';
import type { Policy, Severity } from '../../store/types';

const severityTone: Record<Severity, string> = {
  log: color.muted,
  flag: color.caution,
  block: color.stop,
  halt: color.stop,
};

const severityWord: Record<Severity, string> = {
  log: 'recorded',
  flag: 'flagged',
  block: 'stopped',
  halt: 'agent halted',
};

const comparisonWord: Record<Policy['condition_op'], string> = {
  any: 'any use of',
  equals: 'is',
  not_equals: 'is not',
  contains: 'contains',
  not_contains: 'does not contain',
  endswith: 'ends with',
  not_endswith: 'does not end with',
};

/** Say the rule back as a sentence, so nobody has to read three columns. */
function describe(policy: Policy): string {
  const tool = policy.tool_pattern === '*' ? 'any tool' : policy.tool_pattern;
  if (policy.condition_op === 'any') {
    return `Any use of ${tool} is ${severityWord[policy.severity]}.`;
  }
  return `${tool} where ${policy.condition_field} ${comparisonWord[policy.condition_op]} "${policy.condition_value}" is ${severityWord[policy.severity]}.`;
}

/** Prose stays inside a comfortable measure however wide the window gets. */
const PROSE = { maxWidth: 680 } as const;

export default function PoliciesScreen() {
  const dispatch = useAppDispatch();
  usePolling(() => dispatch(fetchPolicies()), 3000);

  const policies = useAppSelector((s) => s.policies.data);
  const [editing, setEditing] = useState<Policy | 'new' | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async (values: Partial<Policy>) => {
    setBusy(true);
    try {
      if (editing && editing !== 'new') {
        await dispatch(updatePolicy({ id: editing.id, ...values }));
      } else {
        await dispatch(createPolicy(values));
      }
      setEditing(null);
      dispatch(fetchPolicies());
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.panel }}>
      <ScreenHeader title="Policies" note="the rules every action is checked against">
        {editing === null ? (
          <Pressable
            onPress={() => setEditing('new')}
            style={({ pressed }) => ({
              alignSelf: 'flex-start',
              marginTop: space.md,
              paddingHorizontal: space.md,
              paddingVertical: space.sm,
              borderRadius: radius.tight,
              borderWidth: 1,
              borderColor: color.lineBright,
              opacity: pressed ? 0.7 : 1,
            })}
          >
            <Text style={{ ...type.body, color: color.text }}>Add a rule</Text>
          </Pressable>
        ) : null}
      </ScreenHeader>

      <ScrollView>
        {editing !== null ? (
          <PolicyForm
            initial={editing === 'new' ? undefined : editing}
            onSubmit={save}
            onCancel={() => setEditing(null)}
            busy={busy}
          />
        ) : null}

        {policies.map((policy) => (
          <View
            key={policy.id}
            style={{
              borderBottomWidth: 1,
              borderBottomColor: color.line,
              paddingVertical: space.md,
              paddingHorizontal: space.lg,
              opacity: policy.enabled ? 1 : 0.5,
            }}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center' }}>
              <Text style={{ ...type.heading, color: color.text, flex: 1 }}>
                {policy.name}
              </Text>
              <Text
                style={{
                  ...type.small,
                  color: severityTone[policy.severity],
                  marginRight: space.md,
                }}
              >
                {severityWord[policy.severity]}
              </Text>
              {/* One tap. This is operated live, so it must not be a form. */}
              <Switch
                value={policy.enabled}
                onValueChange={(enabled) => {
                  void dispatch(updatePolicy({ id: policy.id, enabled })).then(() =>
                    dispatch(fetchPolicies())
                  );
                }}
                trackColor={{ true: color.clear, false: color.line }}
                accessibilityLabel={`${policy.enabled ? 'Disable' : 'Enable'} ${policy.name}`}
              />
            </View>

            <Text style={{ ...type.body, color: color.muted, marginTop: space.xs, ...PROSE }}>
              {describe(policy)}
            </Text>

            {policy.description ? (
              <Text style={{ ...type.small, color: color.faint, marginTop: 3, ...PROSE }}>
                {policy.description}
              </Text>
            ) : null}

            {!policy.enabled ? (
              <Text style={{ ...type.small, color: color.caution, marginTop: space.xs }}>
                Turned off — actions this rule would have caught now go through.
              </Text>
            ) : null}

            <View style={{ flexDirection: 'row', marginTop: space.sm }}>
              <Pressable onPress={() => setEditing(policy)}>
                <Text style={{ ...type.small, color: color.muted, marginRight: space.lg }}>
                  Edit
                </Text>
              </Pressable>
              <Pressable
                onPress={() => {
                  void dispatch(deletePolicy(policy.id)).then(() =>
                    dispatch(fetchPolicies())
                  );
                }}
              >
                <Text style={{ ...type.small, color: color.faint }}>Delete</Text>
              </Pressable>
            </View>
          </View>
        ))}
      </ScrollView>
    </View>
  );
}
