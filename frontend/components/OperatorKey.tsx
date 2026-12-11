import { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { useOperatorKey } from '../hooks/useOperatorKey';
import { color, font, radius, space, type } from '../theme';

/**
 * Unlocking the console.
 *
 * Anyone with the link can watch. Changing a policy or halting an agent needs
 * the operator key, which lives in this browser and is never compiled into
 * the published bundle.
 */
export function OperatorKey() {
  const { canWrite, save, clear } = useOperatorKey();
  const [entering, setEntering] = useState(false);
  const [draft, setDraft] = useState('');

  if (canWrite) {
    return (
      <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.sm }}>
        <Text style={{ ...type.small, color: color.clear, marginRight: space.md }}>
          Operator key accepted — you can make changes
        </Text>
        <Pressable onPress={clear} accessibilityRole="button">
          <Text style={{ ...type.small, color: color.faint }}>Lock</Text>
        </Pressable>
      </View>
    );
  }

  if (!entering) {
    return (
      <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.sm, flexWrap: 'wrap' }}>
        <Text style={{ ...type.small, color: color.muted, marginRight: space.md }}>
          Read-only. Changes need the operator key.
        </Text>
        <Pressable onPress={() => setEntering(true)} accessibilityRole="button">
          <Text style={{ ...type.small, color: color.text }}>Enter key</Text>
        </Pressable>
      </View>
    );
  }

  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: space.sm, flexWrap: 'wrap' }}>
      <TextInput
        value={draft}
        onChangeText={setDraft}
        secureTextEntry
        autoFocus
        placeholder="Operator key"
        placeholderTextColor={color.faint}
        onSubmitEditing={() => { save(draft); setDraft(''); setEntering(false); }}
        style={{
          fontFamily: font.mono,
          fontSize: 12.5,
          color: color.text,
          backgroundColor: color.sunken,
          borderWidth: 1,
          borderColor: color.line,
          borderRadius: radius.tight,
          paddingHorizontal: space.sm,
          paddingVertical: space.xs,
          minWidth: 220,
          marginRight: space.sm,
        }}
      />
      <Pressable
        onPress={() => { save(draft); setDraft(''); setEntering(false); }}
        accessibilityRole="button"
      >
        <Text style={{ ...type.small, color: color.text, marginRight: space.md }}>Unlock</Text>
      </Pressable>
      <Pressable onPress={() => { setEntering(false); setDraft(''); }}>
        <Text style={{ ...type.small, color: color.faint }}>Cancel</Text>
      </Pressable>
    </View>
  );
}
