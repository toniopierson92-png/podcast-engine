// Lecteur : pochette ou transcription, barre découpée en chapitres titrés, sources, vitesse.
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useRef, useState, type ComponentRef } from 'react';
import { Alert, Linking, Modal, Pressable, ScrollView, View } from 'react-native';

import { Cover, coverMeta } from '@/components/Cover';
import { Back15, Bookmark, ChevronDown, Fwd15, Pause, Play } from '@/components/icons';
import { PlaylistSheet } from '@/components/PlaylistSheet';
import { Chip, ErrorLine, IconButton, Screen, Text } from '@/components/ui';
import { useApi, useQuery, type EpisodeDetail, type Me, type Source } from '@/lib/api';
import { useCatalog } from '@/lib/catalog';
import { useScreenName } from '@/lib/feedback';
import { usePlayer } from '@/lib/player';
import { C, formatDuration } from '@/lib/theme';
import Animated, { FadeIn, useAnimatedStyle, withSpring } from 'react-native-reanimated';
import { feel } from '@/lib/haptics';

const SPEEDS = [1, 1.25, 1.5, 0.75];
const LEVEL_LABELS: Record<string, string> = { debutant: 'débutant', intermediaire: 'intermédiaire', expert: 'expert' };

type Line = { who: string; text: string; heading?: boolean };

function parseTranscript(md: string): Line[] {
  const lines: Line[] = [];
  for (const raw of md.split('\n')) {
    const h = raw.match(/^## (.+)$/);
    if (h) {
      lines.push({ who: '', text: h[1], heading: true });
      continue;
    }
    const m = raw.match(/^\*\*(.+?)\*\* : (.+)$/);
    if (m && !raw.startsWith('**Personnages**')) lines.push({ who: m[1], text: m[2] });
  }
  return lines;
}

export default function PlayerScreen() {
  useScreenName('lecteur');
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useApi();
  const { categoryLabel } = useCatalog();
  const player = usePlayer();
  const ep = useQuery<EpisodeDetail>(`/v1/episodes/${id}`, [id]);
  const me = useQuery<Me>('/v1/me');
  const [view, setView] = useState<'cover' | 'transcript'>('cover');
  const [transcript, setTranscript] = useState<Line[] | null>(null);
  const [sources, setSources] = useState<{ sources: Source[] } | null>(null);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [playlistOpen, setPlaylistOpen] = useState(false);
  const [saved, setSaved] = useState<boolean | null>(null);
  const [isPublic, setPublic] = useState<boolean | null>(null);

  const e = ep.data;
  const isCurrent = player.episode?.id === id;

  // Ouvrir l'écran lance l'épisode (reprise à la dernière position).
  useEffect(() => {
    if (e && !isCurrent) player.open(e);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [e?.id]);

  useEffect(() => {
    if (!e) return;
    setSaved(e.saved);
    setPublic(e.is_public);
    call<{ sources: Source[] }>(`/v1/episodes/${e.id}/sources`).then(setSources).catch(() => {});
  }, [e, call]);

  const showTranscript = async () => {
    setView(view === 'transcript' ? 'cover' : 'transcript');
    if (!transcript && e) {
      try {
        setTranscript(parseTranscript(await call<string>(`/v1/episodes/${e.id}/transcript`)));
      } catch {
        setTranscript([]);
      }
    }
  };

  const toggleSave = async () => {
    if (!e) return;
    const next = !saved;
    setSaved(next);
    await call(`/v1/episodes/${e.id}/save`, { method: next ? 'PUT' : 'DELETE' }).catch(() => setSaved(!next));
  };

  const toggleVisibility = async () => {
    if (!e) return;
    const next = !isPublic;
    setPublic(next);
    await call(`/v1/episodes/${e.id}`, { method: 'PATCH', body: { public: next } }).catch(() => setPublic(!next));
  };

  const report = () => {
    if (!e) return;
    Alert.alert('Signaler cet épisode', 'Contenu faux, choquant ou inapproprié ?', [
      { text: 'Annuler', style: 'cancel' },
      {
        text: 'Signaler',
        style: 'destructive',
        onPress: () =>
          call(`/v1/episodes/${e.id}/report`, { method: 'POST', body: { reason: 'signalé depuis le lecteur' } })
            .then(() => Alert.alert('Merci', 'Le signalement a été envoyé.'))
            .catch((err) => Alert.alert('Signalement impossible', err.message)),
      },
    ]);
  };

  const chapters = isCurrent ? player.chapters : (e?.chapters ?? []);
  const duration = isCurrent ? player.duration : (e?.duration_s ?? 0);
  const position = isCurrent ? player.position : 0;
  const chIdx = isCurrent ? player.chapterIndex : 0;
  // Glisser sur la barre : position visée pendant le geste, appliquée au lâcher.
  const [drag, setDrag] = useState<number | null>(null);
  const barRef = useRef<ComponentRef<typeof View>>(null);
  const bar = useRef({ x: 0, w: 1 });
  const timeAt = (pageX: number) => Math.max(0, Math.min(1, (pageX - bar.current.x) / Math.max(1, bar.current.w))) * duration;
  const shown = drag ?? position;
  const dragIdx = drag !== null ? Math.max(0, chapters.findIndex((c) => drag >= c.start_s && drag < c.end_s)) : chIdx;
  const ch = chapters[dragIdx];
  const coverStyle = useAnimatedStyle(() => ({
    transform: [{ scale: withSpring(isCurrent && player.playing ? 1 : 0.92, { damping: 16, stiffness: 140 }) }],
  }));
  const mine = !!(e && me.data && e.author.id === me.data.id);
  const voices = useMemo(() => e?.characters ?? [], [e]);

  if (ep.error) {
    return (
      <Screen edges={['top', 'bottom']} style={{ padding: 16 }}>
        <IconButton label="Fermer" onPress={() => router.back()}>
          <ChevronDown />
        </IconButton>
        <ErrorLine message={ep.error} onRetry={ep.reload} />
      </Screen>
    );
  }

  return (
    <Screen edges={['top', 'bottom']}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 6 }}>
        <IconButton label="Réduire le lecteur" onPress={() => router.back()} style={{ backgroundColor: C.raised, borderWidth: 0 }}>
          <ChevronDown />
        </IconButton>
        <Text size={14} color={C.muted}>
          En écoute
        </Text>
        <IconButton label={saved ? 'Retirer des enregistrés' : 'Enregistrer'} onPress={toggleSave} style={{ marginRight: 40 }}>
          <Bookmark filled={!!saved} />
        </IconButton>
      </View>

      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24, gap: 18 }}>
        {view === 'cover' ? (
          <Animated.View key="cover" entering={FadeIn.duration(220)} style={coverStyle}>
          <Cover
            keyword={e?.keyword ?? ''}
            category={e?.category ?? 'autres'}
            categoryLabel={categoryLabel(e?.category)}
            meta={e ? coverMeta(e.format, e.duration_min) : ''}
            height={300}
            big={150}
          />
          </Animated.View>
        ) : (
          <Animated.View key="transcript" entering={FadeIn.duration(220)} style={{ height: 300, borderRadius: 28, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, overflow: 'hidden' }}>
            <ScrollView contentContainerStyle={{ padding: 18, gap: 12 }}>
              {(transcript ?? []).map((l, i) =>
                l.heading ? (
                  <Text key={i} size={12} color={C.muted} weight="semibold" style={{ marginTop: 6, textTransform: 'uppercase' }}>
                    {l.text}
                  </Text>
                ) : (
                  <View key={i} style={{ gap: 2 }}>
                    <Text size={12} color={C.muted} weight="semibold">
                      {l.who}
                    </Text>
                    <Text size={15} style={{ lineHeight: 21 }}>
                      {l.text}
                    </Text>
                  </View>
                ),
              )}
              {transcript === null ? <Text color={C.muted}>Chargement…</Text> : null}
            </ScrollView>
          </Animated.View>
        )}

        <View style={{ gap: 4 }}>
          <Text weight="semibold" size={22} style={{ lineHeight: 27 }}>
            {e?.title ?? ''}
          </Text>
          <Text size={13} color={C.muted}>
            {e ? `Niveau ${LEVEL_LABELS[e.level] ?? e.level} · par ${e.author.name}` : ''}
          </Text>
        </View>

        {voices.length ? (
          <View style={{ flexDirection: 'row', gap: 14 }}>
            {voices.map((v) => (
              <View key={v.name} style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: C.line, alignItems: 'center', justifyContent: 'center' }}>
                  <Text weight="bold" size={13}>
                    {v.name.slice(0, 1)}
                  </Text>
                </View>
                <Text size={13} color={C.muted}>
                  {v.name} · {v.voice}
                </Text>
              </View>
            ))}
          </View>
        ) : null}

        <View style={{ gap: 8 }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
            <Text weight="medium" size={15} numberOfLines={1} style={{ flex: 1 }}>
              {ch?.title ?? ''}
            </Text>
            {chapters.length ? (
              <Text size={13} color={C.muted}>
                Chapitre {dragIdx + 1}/{chapters.length}
              </Text>
            ) : null}
          </View>
          {/* Barre découpée en chapitres : toucher ou faire glisser le doigt pour se déplacer ; le chapitre
              visé s'affiche pendant le geste. */}
          <View
            ref={barRef}
            onLayout={() => barRef.current?.measureInWindow((x, _y, w) => (bar.current = { x, w }))}
            onStartShouldSetResponder={() => isCurrent}
            onMoveShouldSetResponder={() => isCurrent}
            onResponderTerminationRequest={() => false}
            onResponderGrant={(ev) => {
              barRef.current?.measureInWindow((x, _y, w) => (bar.current = { x, w }));
              feel('select');
              setDrag(timeAt(ev.nativeEvent.pageX));
            }}
            onResponderMove={(ev) => setDrag(timeAt(ev.nativeEvent.pageX))}
            onResponderRelease={() => {
              if (drag !== null) player.seek(drag);
              setDrag(null);
            }}
            accessibilityRole="adjustable"
            accessibilityLabel="Position de lecture"
            style={{ flexDirection: 'row', gap: 3, height: 28, alignItems: 'center' }}>
            {(chapters.length ? chapters : [{ start_s: 0, end_s: duration || 1, title: '' }]).map((c, i) => {
              const len = Math.max(1, c.end_s - c.start_s);
              const fill = Math.min(1, Math.max(0, (shown - c.start_s) / len));
              const h = drag !== null ? 8 : 4;
              return (
                <View key={i} style={{ flex: len, height: h, borderRadius: h / 2, backgroundColor: C.line, overflow: 'hidden' }}>
                  <View style={{ width: `${fill * 100}%`, height: h, backgroundColor: C.text }} />
                </View>
              );
            })}
          </View>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text size={12} color={C.muted}>
              {formatDuration(shown)}
            </Text>
            <Text size={12} color={C.muted}>
              -{formatDuration(Math.max(0, duration - shown))}
            </Text>
          </View>
        </View>

        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 4 }}>
          <Pressable
            onPress={() => player.setRate(SPEEDS[(SPEEDS.indexOf(player.rate) + 1) % SPEEDS.length])}
            accessibilityLabel="Vitesse de lecture"
            style={{ width: 52, height: 44, alignItems: 'center', justifyContent: 'center' }}>
            <Text weight="semibold">{String(player.rate).replace('.', ',')}×</Text>
          </Pressable>
          <IconButton label="Reculer de 15 secondes" onPress={() => player.skip(-15)} style={{ borderWidth: 0 }} size={56}>
            <Back15 />
          </IconButton>
          <IconButton
            label={isCurrent && player.playing ? 'Pause' : 'Lecture'}
            filled
            size={76}
            onPress={() => (isCurrent ? player.toggle() : e && player.open(e))}>
            {isCurrent && player.playing ? <Pause size={30} color={C.bg} /> : <Play size={26} />}
          </IconButton>
          <IconButton label="Avancer de 15 secondes" onPress={() => player.skip(15)} style={{ borderWidth: 0 }} size={56}>
            <Fwd15 />
          </IconButton>
          <View style={{ width: 52 }} />
        </View>

        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, justifyContent: 'center' }}>
          <Chip label="Transcription" on={view === 'transcript'} onPress={showTranscript} />
          <Chip label={`Sources · ${sources?.sources.length ?? 0}`} onPress={() => setSourcesOpen(true)} />
          <Chip label="+ Playlist" onPress={() => setPlaylistOpen(true)} />
          {mine ? <Chip label={isPublic ? 'Public' : 'Privé'} onPress={toggleVisibility} /> : <Chip label="Signaler" onPress={report} />}
        </View>
        {e?.verification && e.verification.complete === false ? (
          <Text size={12} color={C.muted} style={{ textAlign: 'center' }}>
            Vérification des faits incomplète pour cet épisode.
          </Text>
        ) : null}
        <Text size={12} color={C.faint} style={{ textAlign: 'center' }}>
          Contenu généré par intelligence artificielle
        </Text>
      </ScrollView>

      <PlaylistSheet episodeId={playlistOpen && e ? e.id : null} title={e?.title} onClose={() => setPlaylistOpen(false)} />

      <Modal visible={sourcesOpen} transparent animationType="slide" onRequestClose={() => setSourcesOpen(false)}>
        <View style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.6)' }}>
          <View style={{ maxHeight: '80%', backgroundColor: C.raised, borderTopLeftRadius: 28, borderTopRightRadius: 28, padding: 20, paddingBottom: 36, gap: 12 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <Text weight="bold" size={24}>
                Sources
              </Text>
              <Pressable onPress={() => setSourcesOpen(false)} accessibilityRole="button" hitSlop={10}>
                <Text color={C.muted}>Fermer</Text>
              </Pressable>
            </View>
            <ScrollView contentContainerStyle={{ gap: 14 }}>
              {(sources?.sources ?? []).map((s) => (
                <Pressable key={s.id} onPress={() => s.url && Linking.openURL(s.url)} accessibilityRole="link">
                  <Text size={15} weight="medium">
                    {s.id} · {s.title}
                  </Text>
                  <Text size={12} color={C.muted} numberOfLines={1}>
                    {s.url}
                  </Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        </View>
      </Modal>
    </Screen>
  );
}
