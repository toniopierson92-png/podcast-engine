// Pochette générée : catégorie, durée, format et le mot-clé en très grand, couleur de la catégorie.
import { View, type StyleProp, type ViewStyle } from 'react-native';

import { C, FORMAT_LABELS, categoryColor } from '@/lib/theme';

import { Text } from './ui';

export function Cover({
  keyword,
  category,
  categoryLabel,
  meta,
  height = 180,
  big = 112,
  style,
}: {
  keyword: string;
  category: string;
  categoryLabel?: string;
  meta?: string;
  height?: number;
  big?: number;
  style?: StyleProp<ViewStyle>;
}) {
  const color = categoryColor(category);
  return (
    <View
      style={[
        { height, borderRadius: 28, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, overflow: 'hidden' },
        style,
      ]}>
      {meta !== undefined ? (
        <Text size={13} color={C.muted} style={{ position: 'absolute', left: 18, top: 16 }}>
          <Text size={13} weight="semibold" color={color}>
            {categoryLabel ?? category}
          </Text>
          {meta ? ` · ${meta}` : ''}
        </Text>
      ) : null}
      <Text
        weight="bold"
        size={big}
        color={color}
        // Le mot-clé déborde volontairement de la pochette, comme sur la maquette : boîte très large, sans retour à la ligne.
        style={{ position: 'absolute', left: 10, width: 4000, bottom: -big * 0.25, lineHeight: big * 1.05, opacity: 0.95 }}>
        {keyword || '·'}
      </Text>
    </View>
  );
}

export function coverMeta(format: string, durationMin: number): string {
  const d = durationMin >= 60 ? '1 h' : `${durationMin} min`;
  return [d, FORMAT_LABELS[format] ?? format].filter(Boolean).join(' · ');
}
