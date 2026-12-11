import { Text, View } from 'react-native';

import { color, radius, space, type, verdictColor, verdictLabel } from '../theme';
import type { Verdict } from '../store/types';

/**
 * What happened to one action.
 *
 * Allowed is deliberately the quietest thing here — it is not an achievement,
 * it is the normal case. Only flagged and stopped carry a filled field.
 */
export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const quiet = verdict === 'allowed';

  return (
    <View
      style={{
        paddingHorizontal: space.sm,
        paddingVertical: 2,
        borderRadius: radius.tight,
        borderWidth: 1,
        borderColor: quiet ? color.line : verdictColor[verdict],
        backgroundColor: quiet ? 'transparent' : verdictColor[verdict],
        alignSelf: 'flex-start',
      }}
    >
      <Text
        style={{
          ...type.small,
          color: quiet ? color.muted : color.panel,
          fontWeight: quiet ? '400' : '600',
        }}
      >
        {verdictLabel[verdict]}
      </Text>
    </View>
  );
}
