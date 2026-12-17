import { Geist_400Regular, Geist_500Medium, Geist_600SemiBold, Geist_700Bold, useFonts } from '@expo-google-fonts/geist';
import { DarkTheme, Redirect, Stack, ThemeProvider, useSegments } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { FeedbackButton } from '@/components/FeedbackButton';
import { Intro } from '@/components/Intro';
import { ApiProvider, useApi } from '@/lib/api';
import { CatalogProvider } from '@/lib/catalog';
import { FeedbackProvider } from '@/lib/feedback';
import { PlayerProvider } from '@/lib/player';
import { C } from '@/lib/theme';
import { ToastProvider } from '@/lib/toast';

SplashScreen.preventAutoHideAsync();

const theme = { ...DarkTheme, colors: { ...DarkTheme.colors, background: C.bg, card: C.bg, text: C.text, border: C.border } };

function Gate() {
  const { ready, connection } = useApi();
  const segments = useSegments();
  if (!ready) return null;
  // Première ouverture : on demande l'adresse du serveur et le jeton d'accès de la bêta.
  if (!connection && segments[0] !== 'reglages') return <Redirect href="/reglages" />;
  return null;
}

export default function RootLayout() {
  const [fontsLoaded] = useFonts({ Geist_400Regular, Geist_500Medium, Geist_600SemiBold, Geist_700Bold });

  useEffect(() => {
    if (fontsLoaded) SplashScreen.hideAsync();
  }, [fontsLoaded]);

  if (!fontsLoaded) return null;

  return (
    <SafeAreaProvider>
      <ThemeProvider value={theme}>
        <ApiProvider>
          <CatalogProvider>
            <PlayerProvider>
              <ToastProvider>
              <FeedbackProvider>
                <View style={{ flex: 1, backgroundColor: C.bg }}>
                  <StatusBar style="light" />
                  <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: C.bg } }}>
                    <Stack.Screen name="(tabs)" />
                    <Stack.Screen name="lecteur/[id]" options={{ presentation: 'modal' }} />
                    <Stack.Screen name="generation/[id]" options={{ presentation: 'modal' }} />
                    <Stack.Screen name="reglages" />
                    <Stack.Screen name="playlist/[id]" />
                    <Stack.Screen name="aide" />
                    <Stack.Screen name="legal/[doc]" />
                  </Stack>
                  <Gate />
                  <FeedbackButton />
                  <Intro />
                </View>
              </FeedbackProvider>
              </ToastProvider>
            </PlayerProvider>
          </CatalogProvider>
        </ApiProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
