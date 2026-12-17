// Bouton qui s'enfonce légèrement sous le doigt (ressort), avec une vibration optionnelle.
import { useState } from 'react';
import { Pressable, type PressableProps, type PressableStateCallbackType, type StyleProp, type ViewStyle } from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from 'react-native-reanimated';

import { feel, type Feel } from '@/lib/haptics';

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);
const SPRING = { damping: 18, stiffness: 420, mass: 0.6 };

export type PressyProps = Omit<PressableProps, 'style'> & {
  style?: StyleProp<ViewStyle> | ((state: PressableStateCallbackType) => StyleProp<ViewStyle>);
  /** Taille sous le doigt : 0.97 pour une grande carte, 0.9 pour une petite icône. */
  scaleTo?: number;
  haptic?: Feel | false;
};

export function Pressy({ style, scaleTo = 0.95, haptic = 'tap', onPress, onLongPress, onPressIn, onPressOut, ...rest }: PressyProps) {
  const [pressed, setPressed] = useState(false);
  const scale = useSharedValue(1);
  const animated = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  const base = typeof style === 'function' ? style({ pressed, hovered: false } as PressableStateCallbackType) : style;
  return (
    <AnimatedPressable
      {...rest}
      onPressIn={(e) => {
        setPressed(true);
        scale.value = withSpring(scaleTo, SPRING);
        onPressIn?.(e);
      }}
      onPressOut={(e) => {
        setPressed(false);
        scale.value = withSpring(1, SPRING);
        onPressOut?.(e);
      }}
      onPress={
        onPress
          ? (e) => {
              if (haptic) feel(haptic);
              onPress(e);
            }
          : undefined
      }
      onLongPress={
        onLongPress
          ? (e) => {
              feel('press');
              onLongPress(e);
            }
          : undefined
      }
      style={[base, animated]}
    />
  );
}
