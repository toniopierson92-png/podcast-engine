// Accueil : Feed et Abonnements, comme la maquette.
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, Pressable, RefreshControl, View } from 'react-native';

import { EpisodeCard } from '@/components/EpisodeCard';
import { Empty, ErrorLine, Screen, Text } from '@/components/ui';
import { useApi, useQuery, type Card } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';

const TABS = [
  { id: 'feed', label: 'Feed', caption: 'Ce que la communauté écoute en ce moment' },
  { id: 'abonnements', label: 'Abonnements', caption: 'Les créateurs que tu suis' },
] as const;

export default function FeedScreen() {
  useScreenName('accueil');
  const { call } = useApi();
  const [tab, setTab] = useState<'feed' | 'abonnements'>('feed');
  const { data, error, loading, reload, setData } = useQuery<Card[]>(`/v1/feed?tab=${tab}&limit=40`, [tab]);

  useFocusEffect(
    useCallback(() => {
      reload();
    }, [reload]),
  );

  const toggleSave = async (e: Card) => {
    setData((list) => (list ?? []).map((x) => (x.id === e.id ? { ...x, saved: !e.saved } : x)));
    await call(`/v1/episodes/${e.id}/save`, { method: e.saved ? 'DELETE' : 'PUT' }).catch(() => reload());
  };

  const caption = TABS.find((t) => t.id === tab)!.caption;

  return (
    <Screen>
      <View style={{ paddingTop: 8, paddingBottom: 12, alignItems: 'center', gap: 8 }}>
        <View style={{ flexDirection: 'row', gap: 20, alignItems: 'baseline' }}>
          {TABS.map((t) => (
            <Pressable key={t.id} onPress={() => setTab(t.id)} accessibilityRole="tab" accessibilityState={{ selected: tab === t.id }}>
              <Text weight="bold" size={34} color={tab === t.id ? C.text : C.faint} style={{ lineHeight: 38 }}>
                {t.label}
              </Text>
            </Pressable>
          ))}
        </View>
        <Text size={13} color={C.muted}>
          {caption}
        </Text>
        <View style={{ flexDirection: 'row', gap: 4 }}>
          {TABS.map((t) => (
            <View key={t.id} style={{ width: tab === t.id ? 18 : 4, height: 4, borderRadius: 2, backgroundColor: tab === t.id ? C.text : '#3A3A3A' }} />
          ))}
        </View>
      </View>
      <FlatList
        data={data ?? []}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24, gap: 22 }}
        renderItem={({ item }) => <EpisodeCard e={item} onToggleSave={toggleSave} />}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} tintColor={C.text} />}
        ListHeaderComponent={error ? <ErrorLine message={error} onRetry={reload} /> : undefined}
        ListEmptyComponent={
          !loading && !error ? (
            tab === 'feed' ? (
              <Empty title="Le feed est vide pour l'instant" text="Crée ton premier épisode avec le bouton + : il apparaîtra ici." />
            ) : (
              <Empty title="Aucun abonnement" text="Abonne-toi à un créateur depuis son profil pour voir ses épisodes ici." />
            )
          ) : undefined
        }
      />
    </Screen>
  );
}
