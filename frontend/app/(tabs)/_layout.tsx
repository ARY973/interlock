import { Tabs } from 'expo-router';

import { color, font } from '../../theme';

/**
 * Four screens, named for what a person is doing rather than what the data is
 * called: watching live, reading back a run, setting the rules, clearing the
 * queue of things that need a decision.
 */
export default function TabLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarStyle: {
          backgroundColor: color.sunken,
          borderTopColor: color.line,
          borderTopWidth: 1,
        },
        tabBarActiveTintColor: color.text,
        tabBarInactiveTintColor: color.faint,
        tabBarLabelStyle: { fontFamily: font.sans, fontSize: 12 },
        tabBarIconStyle: { display: 'none' },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Live' }} />
      <Tabs.Screen name="runs" options={{ title: 'Runs' }} />
      <Tabs.Screen name="policies" options={{ title: 'Policies' }} />
      <Tabs.Screen name="incidents" options={{ title: 'Review' }} />
    </Tabs>
  );
}
