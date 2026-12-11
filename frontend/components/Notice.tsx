import { Text, View } from 'react-native';

import { color, space, type } from '../theme';

/**
 * Something went wrong, said in words a person can act on.
 *
 * Every screen that writes shows one of these. A failed save that closes the
 * form and changes nothing is worse than an error — it looks like success.
 */
export function Notice({ message, tone = 'error' }: { message: string; tone?: 'error' | 'ok' }) {
  const accent = tone === 'ok' ? color.clear : color.stop;
  return (
    <View
      style={{
        paddingVertical: space.sm,
        paddingHorizontal: space.lg,
        backgroundColor: tone === 'ok' ? color.clearWash : color.stopWash,
        borderBottomWidth: 1,
        borderBottomColor: accent,
      }}
    >
      <Text style={{ ...type.small, color: accent, maxWidth: 760 }}>{message}</Text>
    </View>
  );
}
