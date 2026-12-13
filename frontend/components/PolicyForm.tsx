import { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { color, font, radius, space, type } from '../theme';
import type { ConditionOp, Policy, Severity } from '../store/types';

const OPERATORS: { value: ConditionOp; label: string }[] = [
  { value: 'any', label: 'any use of this tool' },
  { value: 'equals', label: 'equals' },
  { value: 'not_equals', label: 'does not equal' },
  { value: 'contains', label: 'contains' },
  { value: 'not_contains', label: 'does not contain' },
  { value: 'endswith', label: 'ends with' },
  { value: 'not_endswith', label: 'does not end with' },
];

const SEVERITIES: { value: Severity; label: string; help: string }[] = [
  { value: 'log', label: 'Record it', help: 'allowed, but never invisible' },
  { value: 'flag', label: 'Flag it', help: 'allowed, and a human is told' },
  { value: 'hold', label: 'Ask a person', help: 'the agent waits for approval' },
  { value: 'block', label: 'Stop it', help: 'the action never runs' },
  { value: 'halt', label: 'Halt the agent', help: 'stop it and shut the agent down' },
];

function Field({
  label,
  value,
  onChange,
  placeholder,
  hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  hint?: string;
}) {
  return (
    <View style={{ marginBottom: space.md, minWidth: 190, flex: 1 }}>
      <Text style={{ ...type.label, color: color.muted, marginBottom: space.xs }}>{label}</Text>
      <TextInput
        value={value}
        onChangeText={onChange}
        placeholder={placeholder}
        placeholderTextColor={color.faint}
        style={{
          fontFamily: font.mono,
          fontSize: 12.5,
          color: color.text,
          backgroundColor: color.sunken,
          borderWidth: 1,
          borderColor: color.line,
          borderRadius: radius.tight,
          paddingHorizontal: space.sm,
          paddingVertical: space.sm,
        }}
      />
      {hint ? (
        <Text style={{ ...type.small, color: color.faint, marginTop: 3 }}>{hint}</Text>
      ) : null}
    </View>
  );
}

function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string; help?: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <View style={{ marginBottom: space.md }}>
      <Text style={{ ...type.label, color: color.muted, marginBottom: space.xs }}>{label}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
        {options.map((option) => {
          const selected = option.value === value;
          return (
            <Pressable
              key={option.value}
              onPress={() => onChange(option.value)}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              style={({ pressed }) => ({
                paddingHorizontal: space.md,
                paddingVertical: space.sm,
                marginRight: space.sm,
                marginBottom: space.sm,
                borderRadius: radius.tight,
                borderWidth: 1,
                borderColor: selected ? color.text : color.line,
                backgroundColor: selected ? color.raised : 'transparent',
                opacity: pressed ? 0.7 : 1,
              })}
            >
              <Text style={{ ...type.body, color: selected ? color.text : color.muted }}>
                {option.label}
              </Text>
              {option.help ? (
                <Text style={{ ...type.small, color: color.faint }}>{option.help}</Text>
              ) : null}
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

/**
 * Writing a rule.
 *
 * Deliberately a constrained builder rather than a JSON field. The condition
 * is three typed columns on the server for exactly this reason — a dropdown
 * cannot be mistyped, and this form gets operated live in front of an
 * audience, where a stray brace would be the end of the demonstration.
 */
export function PolicyForm({
  initial,
  onSubmit,
  onCancel,
  busy,
}: {
  initial?: Partial<Policy>;
  onSubmit: (policy: Partial<Policy>) => void;
  onCancel: () => void;
  busy?: boolean;
}) {
  const [name, setName] = useState(initial?.name ?? '');
  const [description, setDescription] = useState(initial?.description ?? '');
  const [toolPattern, setToolPattern] = useState(initial?.tool_pattern ?? '');
  const [field, setField] = useState(initial?.condition_field ?? '');
  const [op, setOp] = useState<ConditionOp>(initial?.condition_op ?? 'any');
  const [conditionValue, setConditionValue] = useState(initial?.condition_value ?? '');
  const [severity, setSeverity] = useState<Severity>(initial?.severity ?? 'flag');

  const needsCondition = op !== 'any';
  // A blank comparison value is the one remaining way to mistype this form:
  // `contains ""` would match every call and stop the whole fleet, and
  // `not_endswith ""` would match nothing at all.
  const complete =
    name.trim() &&
    toolPattern.trim() &&
    (!needsCondition || (field.trim() && conditionValue.trim()));

  return (
    <View
      style={{
        padding: space.lg,
        borderBottomWidth: 1,
        borderBottomColor: color.line,
        backgroundColor: color.raised,
      }}
    >
      <Field
        label="Rule name"
        value={name}
        onChange={setName}
        placeholder="no-external-email"
      />
      <Field
        label="What this rule is for"
        value={description}
        onChange={setDescription}
        placeholder="Customer data must not leave the company by email."
      />
      <Field
        label="Tool"
        value={toolPattern}
        onChange={setToolPattern}
        placeholder="send_email"
        hint="A tool name, or * for every tool. write_* matches by prefix."
      />

      <Choice label="When" options={OPERATORS} value={op} onChange={setOp} />

      {needsCondition ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.md }}>
          <Field
            label="Argument"
            value={field}
            onChange={setField}
            placeholder="recipient"
            hint="A value the agent passes to the tool."
          />
          <Field
            label="Compared with"
            value={conditionValue}
            onChange={setConditionValue}
            placeholder="@northwind.com"
            hint="Required. A rule with nothing to compare against does nothing."
          />
        </View>
      ) : null}

      <Choice label="Then" options={SEVERITIES} value={severity} onChange={setSeverity} />

      <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.sm }}>
        <Pressable
          disabled={!complete || busy}
          onPress={() =>
            onSubmit({
              name: name.trim(),
              description: description.trim(),
              tool_pattern: toolPattern.trim(),
              condition_field: needsCondition ? field.trim() : '',
              condition_op: op,
              condition_value: needsCondition ? conditionValue.trim() : '',
              severity,
            })
          }
          style={({ pressed }) => ({
            paddingHorizontal: space.lg,
            paddingVertical: space.sm,
            borderRadius: radius.tight,
            backgroundColor: complete && !busy ? color.text : color.line,
            opacity: pressed ? 0.8 : 1,
            marginRight: space.md,
          })}
        >
          <Text
            style={{
              ...type.body,
              fontWeight: '600',
              color: complete && !busy ? color.panel : color.faint,
            }}
          >
            {busy ? 'Saving' : initial?.id ? 'Save changes' : 'Add rule'}
          </Text>
        </Pressable>

        <Pressable onPress={onCancel}>
          <Text style={{ ...type.body, color: color.muted }}>Cancel</Text>
        </Pressable>
      </View>
    </View>
  );
}
