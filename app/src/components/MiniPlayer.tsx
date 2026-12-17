// Mini-lecteur au-dessus de la barre d'onglets.
import { router } from 'expo-router';
import { View } from 'react-native';
import Animated, { FadeOutDown, SlideInDown } from 'react-native-reanimated';

import { usePlayer } from '@/lib/player';
import { C } from '@/lib/theme';

import { Pause, Play } from './icons';
import { IconButton, Text } from './ui';
import { Pressy } from './Pressy';

export function MiniPlayer() {
  const p = usePlayer();
  if (!p.episode) return null;
  const ch = p.chapters[p.chapterIndex];
  const pct = p.duration ? Math.min(1, p.position / p.duration) : 0;
  return (
    <Animated.View
      entering={SlideInDown.springify().damping(18)}
      exiting={FadeOutDown}
      style={{
        height: 64,
        marginHorizontal: 12,
        marginBottom: 6,
        borderRadius: 20,
        backgroundColor: C.raised,
        borderWidth: 1,
        borderColor: C.line,
        overflow: 'hidden',
        flexDirection: 'row',
        alignItems: 'center',
        paddingHorizontal: 8,
        gap: 8,
      }}>
      <Pressy
        style={{ flex: 1, flexDirection: 'row', alignItems: 'center', gap: 12 }}
        onPress={() => router.push(`/lecteur/${p.episode!.id}`)}
        scaleTo={0.98}
        accessibilityRole="button"
        accessibilityLabel="Ouvrir le lecteur">
        <View style={{ width: 44, height: 44, borderRadius: 12, backgroundColor: C.line, alignItems: 'center', justifyContent: 'center' }}>
          <Text weight="bold" size={20}>
            {(p.episode.keyword || p.episode.title).slice(0, 1).toUpperCase()}
          </Text>
        </View>
        <View style={{ flex: 1 }}>
          <Text weight="medium" size={14} numberOfLines={1}>
            {p.episode.title}
          </Text>
          <Text size={12} color={C.muted} numberOfLines={1}>
            {ch ? `Ch. ${p.chapterIndex + 1}/${p.chapters.length} · ${ch.title}` : 'En écoute'}
          </Text>
        </View>
      </Pressy>
      <IconButton label={p.playing ? 'Pause' : 'Lecture'} onPress={p.toggle} style={{ borderWidth: 0 }}>
        {p.playing ? <Pause /> : <Play size={20} color={C.text} />}
      </IconButton>
      <View style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 2, backgroundColor: C.line }}>
        <View style={{ width: `${pct * 100}%`, height: 2, backgroundColor: C.text }} />
      </View>
    </Animated.View>
  );
}
