// Bibliothèque : statistiques, créations (avec les épisodes en préparation) et enregistrés.
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, Pressable, RefreshControl, View } from 'react-native';

import { EpisodeRow } from '@/components/EpisodeCard';
import { Chip, Empty, ErrorLine, Screen, Text, Title } from '@/components/ui';
import { useQuery, type Card, type Job, type Me } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';

function Stat({ value, label, onPress }: { value: string; label: string; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={!onPress} style={{ flex: 1, borderRadius: 20, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, padding: 14, gap: 2 }}>
      <Text weight="bold" size={26}>
        {value}
      </Text>
      <Text size={12} color={C.muted}>
        {label}
      </Text>
    </Pressable>
  );
}

export default function LibraryScreen() {
  useScreenName('bibliotheque');
  const [tab, setTab] = useState<'creations' | 'enregistres'>('creations');
  const lib = useQuery<{ pending: Job[]; episodes: Card[] }>(`/v1/library?tab=${tab}&limit=50`, [tab]);
  const me = useQuery<Me>('/v1/me');

  useFocusEffect(
    useCallback(() => {
      lib.reload();
      me.reload();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [tab]),
  );

  const secs = me.data?.listening_seconds ?? 0;
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);

  return (
    <Screen>
      <FlatList
        data={lib.data?.episodes ?? []}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 8, paddingBottom: 24, gap: 16 }}
        refreshControl={<RefreshControl refreshing={lib.loading} onRefresh={lib.reload} tintColor={C.text} />}
        ListHeaderComponent={
          <View style={{ gap: 16 }}>
            <Title>Bibliothèque</Title>
            <View style={{ flexDirection: 'row', gap: 8 }}>
              <Stat value={String(me.data?.episodes_created ?? '–')} label="épisodes créés" />
              <Stat value={h ? `${h} h ${m}` : `${m} min`} label="d'écoute" />
              <Stat value={String(me.data?.tokens.total ?? '–')} label="jetons" onPress={() => router.navigate('/profil')} />
            </View>
            <View style={{ flexDirection: 'row', gap: 8 }}>
              <Chip label="Mes créations" on={tab === 'creations'} onPress={() => setTab('creations')} />
              <Chip label="Enregistrés" on={tab === 'enregistres'} onPress={() => setTab('enregistres')} />
            </View>
            {lib.error ? <ErrorLine message={lib.error} onRetry={lib.reload} /> : null}
            {(lib.data?.pending ?? []).map((j) => (
              <Pressable
                key={j.id}
                onPress={() => router.push(`/generation/${j.id}`)}
                accessibilityRole="button"
                style={{ borderRadius: 20, borderWidth: 1, borderColor: C.line, padding: 14, gap: 6 }}>
                <Text size={12} color={C.muted}>
                  <Text size={12} weight="semibold">
                    {j.status === 'queued' ? 'En file d’attente' : 'En préparation'}
                  </Text>
                  {j.progress.length ? ` · ${j.progress[j.progress.length - 1].message.replace(/^[▶✔⚠\s]+/, '')}` : ''}
                </Text>
                <Text weight="semibold" size={15} numberOfLines={2}>
                  {String(j.request.subject ?? '')}
                </Text>
              </Pressable>
            ))}
          </View>
        }
        renderItem={({ item }) => <EpisodeRow e={item} />}
        ListEmptyComponent={
          !lib.loading ? (
            tab === 'creations' ? (
              <Empty title="Aucune création" text="Tes épisodes apparaîtront ici, même ceux que tu gardes privés." />
            ) : (
              <Empty title="Rien d'enregistré" text="Touche le marque-page d'un épisode pour l'écouter plus tard." />
            )
          ) : undefined
        }
      />
    </Screen>
  );
}
