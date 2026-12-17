// Formes grises qui pulsent pendant le chargement, à la place d'un écran vide.
import { useEffect } from 'react';
import { View, type DimensionValue, type StyleProp, type ViewStyle } from 'react-native';
import Animated, { Easing, useAnimatedStyle, useSharedValue, withRepeat, withTiming } from 'react-native-reanimated';

import { C } from '@/lib/theme';

export function Bone({ w = '100%', h, r = 12, style }: { w?: DimensionValue; h: number; r?: number; style?: StyleProp<ViewStyle> }) {
  const o = useSharedValue(0.45);
  useEffect(() => {
    o.value = withRepeat(withTiming(1, { duration: 750, easing: Easing.inOut(Easing.quad) }), -1, true);
  }, [o]);
  const a = useAnimatedStyle(() => ({ opacity: o.value }));
  return <Animated.View style={[{ width: w, height: h, borderRadius: r, backgroundColor: C.raised }, a, style]} />;
}

export function CardSkeleton() {
  return (
    <View style={{ gap: 10 }}>
      <Bone h={180} r={28} />
      <View style={{ flexDirection: 'row', gap: 12, alignItems: 'center', paddingHorizontal: 4 }}>
        <View style={{ flex: 1, gap: 8 }}>
          <Bone h={16} w="80%" r={8} />
          <Bone h={12} w="45%" r={6} />
        </View>
        <Bone h={44} w={44} r={22} />
      </View>
    </View>
  );
}

export function RowSkeleton() {
  return (
    <View style={{ flexDirection: 'row', gap: 14, alignItems: 'center' }}>
      <Bone h={72} w={72} r={18} />
      <View style={{ flex: 1, gap: 8 }}>
        <Bone h={14} w="85%" r={7} />
        <Bone h={11} w="50%" r={6} />
      </View>
    </View>
  );
}
