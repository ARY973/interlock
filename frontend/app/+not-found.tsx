import { Link, Stack } from 'expo-router';
import { Text, View } from 'react-native';

import { color, space, type } from '../theme';

export default function NotFoundScreen() {
  return (
    <>
      <Stack.Screen options={{ title: 'Not found' }} />
      <View style={{ flex: 1, backgroundColor: color.panel, padding: space.xl }}>
        <Text style={{ ...type.display, color: color.text }}>No such page</Text>
        <Link href="/" style={{ marginTop: space.md }}>
          <Text style={{ ...type.body, color: color.clear }}>Back to the live view</Text>
        </Link>
      </View>
    </>
  );
}
