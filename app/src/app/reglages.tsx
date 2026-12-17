// Première ouverture de la bêta : adresse du serveur (le Mac) et jeton d'accès.
import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, TextInput } from 'react-native';

import { ErrorLine, PrimaryButton, Screen, SectionLabel, Text } from '@/components/ui';
import { useApi } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C, F } from '@/lib/theme';

const input = {
  height: 52,
  borderRadius: 18,
  borderWidth: 1,
  borderColor: C.line,
  backgroundColor: C.card,
  color: C.text,
  paddingHorizontal: 16,
  fontFamily: F.regular,
  fontSize: 16,
} as const;

export default function SettingsScreen() {
  useScreenName('reglages');
  const { connect } = useApi();
  const [server, setServer] = useState('http://');
  const [token, setToken] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    const url = server.trim().replace(/\/+$/, '');
    try {
      const res = await fetch(`${url}/v1/me`, { headers: { Authorization: `Bearer ${token.trim()}` } });
      if (res.status === 401) throw new Error('Jeton refusé par le serveur.');
      if (!res.ok) throw new Error(`Le serveur répond, mais avec une erreur ${res.status}.`);
      await connect({ server: url, token });
      router.replace('/');
    } catch (e) {
      setError(
        e instanceof TypeError
          ? 'Serveur injoignable. Vérifie l’adresse, que le Mac est allumé et que le téléphone est sur le même Wi-Fi.'
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen edges={['top', 'bottom']}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ padding: 20, gap: 18 }} keyboardShouldPersistTaps="handled">
          <Text weight="bold" size={44} style={{ marginTop: 24 }}>
            Ombrevoix
          </Text>
          <Text color={C.muted} style={{ lineHeight: 22 }}>
            Bêta privée. Saisis l’adresse du serveur qui tourne sur ton Mac et ton jeton d’accès : ils t’ont été donnés au
            lancement du serveur.
          </Text>
          <SectionLabel style={{ marginTop: 12, marginBottom: 0 }}>Adresse du serveur</SectionLabel>
          <TextInput
            value={server}
            onChangeText={setServer}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            placeholder="http://192.168.1.20:8000"
            placeholderTextColor="#5E5E5E"
            style={input}
          />
          <SectionLabel style={{ marginBottom: 0 }}>Jeton d’accès</SectionLabel>
          <TextInput
            value={token}
            onChangeText={setToken}
            autoCapitalize="none"
            autoCorrect={false}
            secureTextEntry
            placeholder="pk_…"
            placeholderTextColor="#5E5E5E"
            style={input}
          />
          {error ? <ErrorLine message={error} /> : null}
          <PrimaryButton label="Se connecter" onPress={save} loading={busy} disabled={!token.trim() || server.length < 10} />
        </ScrollView>
      </KeyboardAvoidingView>
    </Screen>
  );
}
