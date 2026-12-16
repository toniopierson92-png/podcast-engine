// Carte du feed (grande pochette) et ligne compacte (recherche, bibliothèque).
import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import type { Card } from '@/lib/api';
import { useCatalog } from '@/lib/catalog';
import { C, categoryColor, formatListens } from '@/lib/theme';

import { Cover, coverMeta } from './Cover';
import { Bookmark, Play } from './icons';
import { IconButton, Text } from './ui';

export function EpisodeCard({ e, onToggleSave }: { e: Card; onToggleSave?: (e: Card) => void }) {
  const { categoryLabel } = useCatalog();
  const open = () => router.push(`/lecteur/${e.id}`);
  return (
    <View style={{ gap: 10 }}>
      <Pressable onPress={open} accessibilityRole="button" accessibilityLabel={`Écouter ${e.title}`}>
        <Cover keyword={e.keyword} category={e.category} categoryLabel={categoryLabel(e.category)} meta={coverMeta(e.format, e.duration_min)} />
      </Pressable>
      <View style={{ flexDirection: 'row', gap: 12, alignItems: 'flex-start', paddingHorizontal: 4 }}>
        <Pressable onPress={open} style={{ flex: 1, gap: 4 }}>
          <Text weight="semibold" size={17} style={{ lineHeight: 21 }}>
            {e.title}
          </Text>
          <Text size={13} color={C.muted}>
            par {e.author.name} · {formatListens(e.listens)} écoute{e.listens > 1 ? 's' : ''}
          </Text>
        </Pressable>
        {onToggleSave ? (
          <IconButton label={e.saved ? 'Retirer des enregistrés' : 'Enregistrer'} onPress={() => onToggleSave(e)}>
            <Bookmark filled={e.saved} />
          </IconButton>
        ) : null}
        <IconButton label="Écouter" filled onPress={open}>
          <Play />
        </IconButton>
      </View>
    </View>
  );
}

export function EpisodeRow({ e, right, onLongPress }: { e: Card; right?: React.ReactNode; onLongPress?: () => void }) {
  const { categoryLabel } = useCatalog();
  const progress = e.position_s && e.duration_s ? Math.min(1, e.position_s / e.duration_s) : 0;
  return (
    <Pressable
      onPress={() => router.push(`/lecteur/${e.id}`)}
      onLongPress={onLongPress}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexDirection: 'row', gap: 14, alignItems: 'center', opacity: pressed ? 0.75 : 1 })}>
      <Cover keyword={e.keyword} category={e.category} height={72} big={40} style={{ width: 72, borderRadius: 18 }} />
      <View style={{ flex: 1, gap: 4 }}>
        <Text weight="semibold" size={15} numberOfLines={2}>
          {e.title}
        </Text>
        <Text size={12} color={C.muted} numberOfLines={1}>
          <Text size={12} color={categoryColor(e.category)} weight="semibold">
            {categoryLabel(e.category)}
          </Text>
          {' · '}
          {coverMeta(e.format, e.duration_min)}
          {e.is_public ? '' : ' · privé'}
        </Text>
        {progress > 0 ? (
          <View style={{ height: 3, borderRadius: 2, backgroundColor: C.line, marginTop: 2 }}>
            <View style={{ width: `${progress * 100}%`, height: 3, borderRadius: 2, backgroundColor: C.text }} />
          </View>
        ) : null}
      </View>
      {right}
    </Pressable>
  );
}
