// Écran d'ouverture : le logo (onde et reflet) s'anime, le nom apparaît lettre par lettre, puis l'écran s'efface
// vers l'appli (environ 2 secondes ; toucher l'écran passe directement).
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  FadeIn,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { Text } from '@/components/ui';
import { feel } from '@/lib/haptics';
import { C } from '@/lib/theme';

const NAME = 'Ombrevoix';
// Logo « Onde et reflet » : 5 barres symétriques blanches posées sur une ligne, et leur reflet en ombre dessous.
const HEIGHTS = [20, 38, 56, 38, 20];
const K = 1.5;
const BAR_W = 11;

function Bar({ i, reflect }: { i: number; reflect?: boolean }) {
  const h = useSharedValue(0);
  useEffect(() => {
    // Les barres montent du centre vers les bords, puis respirent doucement, comme une voix.
    const d = [2, 1, 0, 1, 2][i] * 90;
    h.value = withDelay(
      d,
      withSequence(
        withTiming(1, { duration: 420, easing: Easing.out(Easing.back(2)) }),
        withRepeat(withSequence(withTiming(0.82, { duration: 380 }), withTiming(1, { duration: 380 })), -1, true),
      ),
    );
  }, [h, i]);
  const a = useAnimatedStyle(() => ({ transform: [{ scaleY: h.value }] }));
  const height = HEIGHTS[i] * K;
  return (
    <Animated.View
      style={[
        {
          width: BAR_W,
          height,
          borderRadius: BAR_W / 2,
          backgroundColor: C.text,
          opacity: reflect ? 0.16 : 1,
          transformOrigin: reflect ? 'top' : 'bottom',
        },
        a,
      ]}
    />
  );
}

function Logo() {
  return (
    <View style={{ alignItems: 'center' }}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 8, height: 56 * K }}>
        {HEIGHTS.map((_, i) => (
          <Bar key={i} i={i} />
        ))}
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 8, height: 56 * K * 0.6, marginTop: 6, overflow: 'hidden' }}>
        {HEIGHTS.map((_, i) => (
          <Bar key={i} i={i} reflect />
        ))}
      </View>
    </View>
  );
}

function Letter({ ch, i }: { ch: string; i: number }) {
  const y = useSharedValue(24);
  const o = useSharedValue(0);
  useEffect(() => {
    const d = 350 + i * 55;
    y.value = withDelay(d, withTiming(0, { duration: 380, easing: Easing.out(Easing.back(1.6)) }));
    o.value = withDelay(d, withTiming(1, { duration: 300 }));
  }, [y, o, i]);
  const a = useAnimatedStyle(() => ({ opacity: o.value, transform: [{ translateY: y.value }] }));
  return (
    <Animated.View style={a}>
      <Text weight="bold" size={52} style={{ letterSpacing: -2, lineHeight: 60 }}>
        {ch}
      </Text>
    </Animated.View>
  );
}

export function Intro() {
  const [gone, setGone] = useState(false);
  const fade = useSharedValue(1);
  const scale = useSharedValue(1);

  const leave = () => {
    fade.value = withTiming(0, { duration: 380 }, (ok) => ok && runOnJS(setGone)(true));
    scale.value = withTiming(1.08, { duration: 380 });
  };

  useEffect(() => {
    const t1 = setTimeout(() => feel('tap'), 350 + NAME.length * 55);
    const t2 = setTimeout(leave, 2100);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const a = useAnimatedStyle(() => ({ opacity: fade.value, transform: [{ scale: scale.value }] }));
  if (gone) return null;
  return (
    <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: C.bg, zIndex: 100 }, a]}>
      <Pressable onPress={leave} accessibilityLabel="Passer l'introduction" style={{ flex: 1, alignItems: 'center', justifyContent: 'center', gap: 18 }}>
        <Logo />
        <View style={{ flexDirection: 'row' }}>
          {NAME.split('').map((ch, i) => (
            <Letter key={i} ch={ch} i={i} />
          ))}
        </View>
        <Animated.View entering={FadeIn.delay(1000).duration(500)}>
          <Text size={15} color={C.muted}>
            Le podcast de tes questions
          </Text>
        </Animated.View>
      </Pressable>
    </Animated.View>
  );
}
