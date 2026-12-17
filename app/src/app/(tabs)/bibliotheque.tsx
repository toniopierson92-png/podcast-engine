// Bibliothèque : statistiques, créations (avec les épisodes en préparation), enregistrés et playlists.
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, RefreshControl, TextInput, View } from 'react-native';

import { Cover } from '@/components/Cover';
import { EpisodeRow } from '@/components/EpisodeCard';
import { Plus } from '@/components/icons';
import { PlaylistSheet } from '@/components/PlaylistSheet';
import { Chip, Empty, ErrorLine, Screen, Text, Title } from '@/components/ui';
import { useApi, useQuery, type Card, type Job, type Me, type Playlist } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C, F } from '@/lib/theme';
import { Pressy } from '@/components/Pressy';
import { Appear } from '@/components/Appear';
import { RowSkeleton } from '@/components/Skeleton';

function Stat({ value, label, onPress }: { value: string; label: string; onPress?: () => void }) {
  return (
    <Pressy onPress={onPress} disabled={!onPress} style={{ flex: 1, borderRadius: 20, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, padding: 14, gap: 2 }}>
      <Text weight="bold" size={26}>
        {value}
      </Text>
      <Text size={12} color={C.muted}>
        {label}
      </Text>
    </Pressy>
  );
}

function PlaylistRow({ p }: { p: Playlist }) {
  return (
    <Pressy
      onPress={() => router.push(`/playlist/${p.id}`)}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexDirection: 'row', gap: 14, alignItems: 'center', opacity: pressed ? 0.75 : 1 })}>
      <Cover keyword={p.keyword ?? ''} category={p.category ?? 'autres'} height={72} big={40} style={{ width: 72, borderRadius: 18 }} />
      <View style={{ flex: 1, gap: 4 }}>
        <Text weight="semibold" size={16} numberOfLines={1}>
          {p.name}
        </Text>
        <Text size={12} color={C.muted}>
          {p.count} épisode{p.count > 1 ? 's' : ''}
        </Text>
      </View>
    </Pressy>
  );
}

type Tab = 'creations' | 'enregistres' | 'playlists';

export default function LibraryScreen() {
  useScreenName('bibliotheque');
  const { call } = useApi();
  const [tab, setTab] = useState<Tab>('creations');
  const [adding, setAdding] = useState<Card | null>(null);
  const lib = useQuery<{ pending: Job[]; episodes: Card[] }>(
    tab === 'playlists' ? null : `/v1/library?tab=${tab}&limit=50`,
    [tab],
  );
  const lists = useQuery<Playlist[]>(tab === 'playlists' ? '/v1/playlists' : null, [tab]);
  const me = useQuery<Me>('/v1/me');

  const [newName, setNewName] = useState<string | null>(null);
  const createPlaylist = async () => {
    const name = newName?.trim();
    setNewName(null);
    if (!name) return;
    await call('/v1/playlists', { method: 'POST', body: { name } }).catch(() => {});
    lists.reload();
  };

  useFocusEffect(
    useCallback(() => {
      if (tab === 'playlists') lists.reload();
      else lib.reload();
      me.reload();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [tab]),
  );

  const secs = me.data?.listening_seconds ?? 0;
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);

  return (
    <Screen>
      <FlatList<Card | Playlist>
        data={tab === 'playlists' ? (lists.data ?? []) : (lib.data?.episodes ?? [])}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 8, paddingBottom: 24, gap: 16 }}
        refreshControl={
          <RefreshControl
            refreshing={tab === 'playlists' ? lists.loading : lib.loading}
            onRefresh={tab === 'playlists' ? lists.reload : lib.reload}
            tintColor={C.text}
          />
        }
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
              <Chip label="Playlists" on={tab === 'playlists'} onPress={() => setTab('playlists')} />
            </View>
            {tab === 'playlists' && newName !== null ? (
              <TextInput
                value={newName}
                onChangeText={setNewName}
                autoFocus
                placeholder="Nom de la playlist"
                placeholderTextColor="#5E5E5E"
                maxLength={60}
                returnKeyType="done"
                onSubmitEditing={createPlaylist}
                onBlur={createPlaylist}
                accessibilityLabel="Nom de la nouvelle playlist"
                style={{
                  height: 52,
                  borderRadius: 26,
                  borderWidth: 1,
                  borderColor: C.line,
                  backgroundColor: C.card,
                  paddingHorizontal: 18,
                  color: C.text,
                  fontFamily: F.regular,
                  fontSize: 16,
                }}
              />
            ) : tab === 'playlists' ? (
              <Pressy
                onPress={() => setNewName('')}
                accessibilityRole="button"
                style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 14, opacity: pressed ? 0.75 : 1 })}>
                <View style={{ width: 72, height: 72, borderRadius: 18, backgroundColor: C.text, alignItems: 'center', justifyContent: 'center' }}>
                  <Plus size={26} />
                </View>
                <Text weight="semibold" size={16}>
                  Nouvelle playlist
                </Text>
              </Pressy>
            ) : (
              <Text size={12} color={C.muted}>
                Astuce : appuie longtemps sur un épisode pour le ranger dans une playlist.
              </Text>
            )}
            {lists.error ? <ErrorLine message={lists.error} onRetry={lists.reload} /> : null}
            {lib.error ? <ErrorLine message={lib.error} onRetry={lib.reload} /> : null}
            {(lib.data?.pending ?? []).map((j) => (
              <Pressy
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
              </Pressy>
            ))}
          </View>
        }
        renderItem={({ item, index }) => (
          <Appear index={index}>
            {tab === 'playlists' ? (
              <PlaylistRow p={item as Playlist} />
            ) : (
              <EpisodeRow e={item as Card} onLongPress={() => setAdding(item as Card)} />
            )}
          </Appear>
        )}
        ListEmptyComponent={
          (tab === 'playlists' ? lists.loading && !lists.data : lib.loading && !lib.data) ? (
            <View style={{ gap: 16 }}>
              <RowSkeleton />
              <RowSkeleton />
              <RowSkeleton />
            </View>
          ) : tab === 'playlists' ? (
            !lists.loading ? (
              <Empty title="Aucune playlist" text="Range tes épisodes par thème : appuie longtemps sur un épisode, ou sur « + Playlist » dans le lecteur." />
            ) : undefined
          ) : !lib.loading ? (
            tab === 'creations' ? (
              <Empty title="Aucune création" text="Tes épisodes apparaîtront ici, même ceux que tu gardes privés." />
            ) : (
              <Empty title="Rien d'enregistré" text="Touche le marque-page d'un épisode pour l'écouter plus tard." />
            )
          ) : undefined
        }
      />
      <PlaylistSheet episodeId={adding?.id ?? null} title={adding?.title} onClose={() => setAdding(null)} />
    </Screen>
  );
}
