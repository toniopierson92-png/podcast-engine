// Apparition douce des éléments d'une liste, l'un après l'autre (les 8 premiers seulement, pour rester vif).
import type { ReactNode } from 'react';
import type { StyleProp, ViewStyle } from 'react-native';
import Animated, { FadeInDown } from 'react-native-reanimated';

export function Appear({ index = 0, children, style }: { index?: number; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return (
    <Animated.View entering={FadeInDown.duration(320).delay(Math.min(index, 8) * 45).springify().damping(20)} style={style}>
      {children}
    </Animated.View>
  );
}
