import { Text, View } from 'react-native';

import { color, space, type } from '../theme';

/** A counter. The number leads; the word explains it. */
export function StatTile({
  value,
  label,
  tone = color.text,
}: {
  value: number | string;
  label: string;
  tone?: string;
}) {
  return (
    <View style={{ marginRight: space.xl }}>
      <Text style={{ ...type.figure, color: tone }}>{value}</Text>
      <Text style={{ ...type.small, color: color.muted, marginTop: -2 }}>{label}</Text>
    </View>
  );
}
