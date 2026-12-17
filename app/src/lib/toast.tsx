// Petit bandeau de confirmation (« Ajouté à… », « Enregistré ») qui glisse en bas de l'écran puis s'efface.
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { View } from 'react-native';
import Animated, { FadeOutDown, SlideInDown } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Text } from '@/components/ui';

import { C } from './theme';

const ToastContext = createContext<(message: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const [msg, setMsg] = useState<{ id: number; text: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const show = useCallback((text: string) => {
    if (timer.current) clearTimeout(timer.current);
    setMsg({ id: Date.now(), text });
    timer.current = setTimeout(() => setMsg(null), 1800);
  }, []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <View pointerEvents="none" style={{ position: 'absolute', left: 0, right: 0, bottom: insets.bottom + 150, alignItems: 'center' }}>
        {msg ? (
          <Animated.View
            key={msg.id}
            entering={SlideInDown.springify().damping(18)}
            exiting={FadeOutDown.duration(200)}
            style={{ backgroundColor: C.text, borderRadius: 22, paddingHorizontal: 18, paddingVertical: 11, maxWidth: '86%' }}>
            <Text weight="semibold" size={14} color={C.bg} numberOfLines={2}>
              {msg.text}
            </Text>
          </Animated.View>
        ) : null}
      </View>
    </ToastContext.Provider>
  );
}

export function useToast(): (message: string) => void {
  return useContext(ToastContext);
}
