// Briques d'interface communes, au style « Verre fumé ».
import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  Text as RNText,
  View,
  type PressableProps,
  type StyleProp,
  type TextProps,
  type TextStyle,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { C, F } from '@/lib/theme';

type Weight = 'regular' | 'medium' | 'semibold' | 'bold';

export function Text({
  weight = 'regular',
  size = 15,
  color = C.text,
  style,
  ...rest
}: TextProps & { weight?: Weight; size?: number; color?: string }) {
  return (
    <RNText
      {...rest}
      style={[{ fontFamily: F[weight], fontSize: size, color, letterSpacing: size >= 28 ? -size * 0.04 : 0 }, style]}
    />
  );
}

export function Screen({ children, style, edges }: { children: ReactNode; style?: StyleProp<ViewStyle>; edges?: ('top' | 'bottom')[] }) {
  return (
    <SafeAreaView edges={edges ?? ['top']} style={[{ flex: 1, backgroundColor: C.bg }, style]}>
      {children}
    </SafeAreaView>
  );
}

export function Title({ children }: { children: ReactNode }) {
  return (
    <Text weight="bold" size={37} style={{ lineHeight: 40, marginBottom: 12 }}>
      {children}
    </Text>
  );
}

export function Chip({
  label,
  sub,
  on,
  onPress,
  style,
  disabled,
}: {
  label: string;
  sub?: string;
  on?: boolean;
  onPress?: () => void;
  style?: StyleProp<ViewStyle>;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: !!on, disabled: !!disabled }}
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        {
          minHeight: 44,
          paddingHorizontal: 16,
          borderRadius: 22,
          borderWidth: 1,
          borderColor: on ? C.text : C.line,
          backgroundColor: on ? C.text : 'transparent',
          alignItems: 'center',
          justifyContent: 'center',
          opacity: disabled ? 0.35 : pressed ? 0.8 : 1,
        },
        style,
      ]}>
      <Text weight="medium" size={15} color={on ? C.bg : C.text}>
        {label}
      </Text>
      {sub ? (
        <Text size={11} color={on ? C.bg : C.muted}>
          {sub}
        </Text>
      ) : null}
    </Pressable>
  );
}

export function PrimaryButton({
  label,
  onPress,
  loading,
  disabled,
  right,
  style,
}: {
  label: string;
  onPress?: () => void;
  loading?: boolean;
  disabled?: boolean;
  right?: ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={disabled || loading}
      style={({ pressed }) => [
        {
          height: 60,
          borderRadius: 30,
          backgroundColor: C.text,
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: right ? 'space-between' : 'center',
          paddingLeft: 24,
          paddingRight: right ? 8 : 24,
          opacity: disabled ? 0.4 : pressed ? 0.85 : 1,
        },
        style,
      ]}>
      {loading ? <ActivityIndicator color={C.bg} /> : <Text weight="semibold" size={17} color={C.bg}>{label}</Text>}
      {right && !loading ? right : null}
    </Pressable>
  );
}

export function IconButton({
  label,
  onPress,
  children,
  filled,
  size = 44,
  style,
  ...rest
}: PressableProps & { label: string; children: ReactNode; filled?: boolean; size?: number; style?: StyleProp<ViewStyle> }) {
  return (
    <Pressable
      {...rest}
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={6}
      style={({ pressed }) => [
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          borderWidth: filled ? 0 : 1,
          borderColor: C.line,
          backgroundColor: filled ? C.text : 'transparent',
          alignItems: 'center',
          justifyContent: 'center',
          opacity: pressed ? 0.7 : 1,
        },
        style,
      ]}>
      {children}
    </Pressable>
  );
}

export function SectionLabel({ children, style }: { children: ReactNode; style?: StyleProp<TextStyle> }) {
  return (
    <Text size={13} color={C.muted} weight="medium" style={[{ marginBottom: 10, textTransform: 'uppercase', letterSpacing: 0.6 }, style]}>
      {children}
    </Text>
  );
}

export function Empty({ title, text }: { title: string; text?: string }) {
  return (
    <View style={{ paddingVertical: 48, alignItems: 'center', gap: 8, paddingHorizontal: 24 }}>
      <Text weight="semibold" size={17} style={{ textAlign: 'center' }}>
        {title}
      </Text>
      {text ? (
        <Text color={C.muted} style={{ textAlign: 'center', lineHeight: 21 }}>
          {text}
        </Text>
      ) : null}
    </View>
  );
}

export function ErrorLine({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <View style={{ padding: 16, borderRadius: 16, backgroundColor: '#2A1212', gap: 8, marginVertical: 8 }}>
      <Text color="#FFB4B4">{message}</Text>
      {onRetry ? (
        <Pressable onPress={onRetry} accessibilityRole="button">
          <Text weight="semibold">Réessayer</Text>
        </Pressable>
      ) : null}
    </View>
  );
}
