// Une playlist : ses épisodes (du dernier ajouté au premier), renommer, supprimer, retirer un épisode.
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { Alert, FlatList, RefreshControl, TextInput, View } from 'react-native';

import { EpisodeRow } from '@/components/EpisodeCard';
import { ChevronDown, Close } from '@/components/icons';
import { Empty, ErrorLine, IconButton, Screen, Text } from '@/components/ui';
import { useApi, useQuery, type Card, type Playlist } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C, F } from '@/lib/theme';
import { Pressy } from '@/components/Pressy';

export default function PlaylistScreen() {
  useScreenName('playlist');
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useApi();
  const pl = useQuery<Playlist & { episodes: Card[] }>(`/v1/playlists/${id}`, [id]);
  const [name, setName] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      pl.reload();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [id]),
  );

  const rename = async () => {
    const n = name?.trim();
    setName(null);
    if (!n || n === pl.data?.name) return;
    await call(`/v1/playlists/${id}`, { method: 'PATCH', body: { name: n } }).catch(() => {});
    pl.reload();
  };

  const remove = (e: Card) =>
    Alert.alert('Retirer de la playlist ?', e.title, [
      { text: 'Annuler', style: 'cancel' },
      {
        text: 'Retirer',
        style: 'destructive',
        onPress: async () => {
          pl.setData((d) => (d ? { ...d, episodes: d.episodes.filter((x) => x.id !== e.id) } : d));
          await call(`/v1/playlists/${id}/episodes/${e.id}`, { method: 'DELETE' }).catch(() => pl.reload());
        },
      },
    ]);

  const destroy = () =>
    Alert.alert('Supprimer la playlist ?', 'Les épisodes ne sont pas supprimés, seulement la playlist.', [
      { text: 'Annuler', style: 'cancel' },
      {
        text: 'Supprimer',
        style: 'destructive',
        onPress: async () => {
          await call(`/v1/playlists/${id}`, { method: 'DELETE' }).catch(() => {});
          router.back();
        },
      },
    ]);

  const episodes = pl.data?.episodes ?? [];

  return (
    <Screen>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingTop: 4 }}>
        <IconButton label="Retour" onPress={() => router.back()} style={{ transform: [{ rotate: '90deg' }] }}>
          <ChevronDown />
        </IconButton>
        <Pressy onPress={destroy} accessibilityRole="button" hitSlop={10}>
          <Text size={14} color={C.muted}>
            Supprimer
          </Text>
        </Pressy>
      </View>
      <FlatList
        data={episodes}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 12, paddingBottom: 24, gap: 16 }}
        refreshControl={<RefreshControl refreshing={pl.loading} onRefresh={pl.reload} tintColor={C.text} />}
        ListHeaderComponent={
          <View style={{ gap: 6, marginBottom: 6 }}>
            {name !== null ? (
              <TextInput
                value={name}
                onChangeText={setName}
                autoFocus
                maxLength={60}
                returnKeyType="done"
                onSubmitEditing={rename}
                onBlur={rename}
                accessibilityLabel="Nom de la playlist"
                style={{ color: C.text, fontFamily: F.bold, fontSize: 34, letterSpacing: -1.4, paddingVertical: 0 }}
              />
            ) : (
              <Pressy onPress={() => setName(pl.data?.name ?? '')} accessibilityRole="button" accessibilityHint="Renommer">
                <Text weight="bold" size={34} style={{ lineHeight: 38 }}>
                  {pl.data?.name ?? ' '}
                </Text>
              </Pressy>
            )}
            <Text size={13} color={C.muted}>
              {episodes.length} épisode{episodes.length > 1 ? 's' : ''} · touche le nom pour le changer
            </Text>
            {pl.error ? <ErrorLine message={pl.error} onRetry={pl.reload} /> : null}
          </View>
        }
        renderItem={({ item }) => (
          <EpisodeRow
            e={item}
            onLongPress={() => remove(item)}
            right={
              <Pressy onPress={() => remove(item)} accessibilityRole="button" accessibilityLabel="Retirer de la playlist" hitSlop={10}>
                <Close size={16} color={C.muted} />
              </Pressy>
            }
          />
        )}
        ListEmptyComponent={
          !pl.loading && !pl.error ? (
            <Empty title="Playlist vide" text="Dans le lecteur, touche « + Playlist » pour y ranger un épisode." />
          ) : undefined
        }
      />
    </Screen>
  );
}
