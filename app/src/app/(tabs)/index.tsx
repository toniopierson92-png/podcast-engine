// Accueil : le feed de la communauté (la section Abonnements a été retirée après la bêta).
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, RefreshControl, View } from 'react-native';

import { EpisodeCard } from '@/components/EpisodeCard';
import { Empty, ErrorLine, Screen, Text } from '@/components/ui';
import { useApi, useQuery, type Card } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';
import { Appear } from '@/components/Appear';
import { PlaylistSheet } from '@/components/PlaylistSheet';
import { CardSkeleton } from '@/components/Skeleton';
import { useToast } from '@/lib/toast';

export default function FeedScreen() {
  useScreenName('accueil');
  const { call } = useApi();
  const { data, error, loading, reload, setData } = useQuery<Card[]>('/v1/feed?tab=feed&limit=40', []);

  useFocusEffect(
    useCallback(() => {
      reload();
    }, [reload]),
  );

  const toast = useToast();
  const [adding, setAdding] = useState<Card | null>(null);
  const toggleSave = async (e: Card) => {
    toast(e.saved ? 'Retiré des enregistrés' : 'Enregistré dans ta bibliothèque');
    setData((list) => (list ?? []).map((x) => (x.id === e.id ? { ...x, saved: !e.saved } : x)));
    await call(`/v1/episodes/${e.id}/save`, { method: e.saved ? 'DELETE' : 'PUT' }).catch(() => reload());
  };

  return (
    <Screen>
      <View style={{ paddingTop: 8, paddingBottom: 12, alignItems: 'center', gap: 6 }}>
        <Text weight="bold" size={34} style={{ lineHeight: 38 }}>
          Feed
        </Text>
        <Text size={13} color={C.muted}>
          Ce que la communauté écoute en ce moment
        </Text>
      </View>
      <FlatList
        data={data ?? []}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24, gap: 22 }}
        renderItem={({ item, index }) => (
          <Appear index={index}>
            <EpisodeCard e={item} onToggleSave={toggleSave} onLongPress={() => setAdding(item)} />
          </Appear>
        )}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} tintColor={C.text} />}
        ListHeaderComponent={error ? <ErrorLine message={error} onRetry={reload} /> : undefined}
        ListEmptyComponent={
          loading && !data ? (
            <View style={{ gap: 22 }}>
              <CardSkeleton />
              <CardSkeleton />
            </View>
          ) : !loading && !error ? <Empty title="Le feed est vide pour l'instant" text="Crée ton premier épisode avec le bouton + : il apparaîtra ici." /> : undefined
        }
      />
      <PlaylistSheet episodeId={adding?.id ?? null} title={adding?.title} onClose={() => setAdding(null)} />
    </Screen>
  );
}
