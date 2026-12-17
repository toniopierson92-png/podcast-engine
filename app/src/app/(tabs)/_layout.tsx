import { Tabs } from 'expo-router';
import type { BottomTabBarProps } from 'expo-router/tabs';
import { View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Home, Library, Plus, Search, User } from '@/components/icons';
import { MiniPlayer } from '@/components/MiniPlayer';
import { Pressy } from '@/components/Pressy';
import { Text } from '@/components/ui';
import { C } from '@/lib/theme';

const ITEMS: Record<string, { label: string; Icon?: typeof Home }> = {
  index: { label: 'Accueil', Icon: Home },
  recherche: { label: 'Recherche', Icon: Search },
  creer: { label: 'Créer' },
  bibliotheque: { label: 'Bibliothèque', Icon: Library },
  profil: { label: 'Profil', Icon: User },
};

function TabBar({ state, navigateToTab }: BottomTabBarProps) {
  const insets = useSafeAreaInsets();
  return (
    <View style={{ backgroundColor: C.bg, paddingBottom: Math.max(insets.bottom, 8), paddingTop: 6 }}>
      <MiniPlayer />
      <View style={{ height: 56, flexDirection: 'row', alignItems: 'center' }}>
        {state.routes.map((route, i) => {
          const item = ITEMS[route.name];
          if (!item) return null;
          const focused = state.index === i;
          const go = () => {
            if (!focused) navigateToTab(route.key);
          };
          if (route.name === 'creer') {
            return (
              <Pressy key={route.key} onPress={go} haptic="press" scaleTo={0.88} accessibilityRole="button" accessibilityLabel="Créer" style={{ flex: 1, alignItems: 'center' }}>
                <View style={{ width: 52, height: 36, borderRadius: 18, backgroundColor: C.text, alignItems: 'center', justifyContent: 'center' }}>
                  <Plus />
                </View>
              </Pressy>
            );
          }
          const color = focused ? C.text : C.muted;
          const Icon = item.Icon!;
          return (
            <Pressy
              key={route.key}
              onPress={go}
              haptic="select"
              scaleTo={0.88}
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              style={{ flex: 1, alignItems: 'center', gap: 4 }}>
              <Icon color={color} />
              <Text size={11} color={color}>
                {item.label}
              </Text>
            </Pressy>
          );
        })}
      </View>
    </View>
  );
}

export default function TabsLayout() {
  return (
    <Tabs tabBar={(props) => <TabBar {...props} />} screenOptions={{ headerShown: false }}>
      <Tabs.Screen name="index" />
      <Tabs.Screen name="recherche" />
      <Tabs.Screen name="creer" />
      <Tabs.Screen name="bibliotheque" />
      <Tabs.Screen name="profil" />
    </Tabs>
  );
}
