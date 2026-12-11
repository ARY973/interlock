import { Text, View } from 'react-native';

import { color, space, type } from '../theme';

export function ScreenHeader({
  title,
  note,
  children,
}: {
  title: string;
  note?: string;
  children?: React.ReactNode;
}) {
  return (
    <View
      style={{
        paddingHorizontal: space.lg,
        paddingTop: space.lg,
        paddingBottom: space.md,
        borderBottomWidth: 1,
        borderBottomColor: color.line,
        backgroundColor: color.panel,
      }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'baseline', flexWrap: 'wrap' }}>
        <Text style={{ ...type.display, color: color.text }}>{title}</Text>
        {note ? (
          <Text style={{ ...type.label, color: color.muted, marginLeft: space.md }}>
            {note}
          </Text>
        ) : null}
      </View>
      {children}
    </View>
  );
}
