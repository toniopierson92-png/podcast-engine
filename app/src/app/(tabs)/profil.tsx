// Profil : jetons, formules, puis la partie « compte » habituelle : nom, lecture, aide, textes légaux,
// déconnexion et suppression du compte.
import { router, useFocusEffect } from 'expo-router';
import Constants from 'expo-constants';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Alert, ScrollView, TextInput, View } from 'react-native';

import { Chip, ErrorLine, Screen, SectionLabel, Text, Title } from '@/components/ui';
import { ChevronDown } from '@/components/icons';
import { useApi, useQuery, type Me, type Plan } from '@/lib/api';
import { loadPref, savePref } from '@/lib/config';
import { useScreenName } from '@/lib/feedback';
import { usePlayer } from '@/lib/player';
import { C, F } from '@/lib/theme';
import { Pressy } from '@/components/Pressy';

const RATES = [0.8, 1, 1.2, 1.5, 2];

// Une ligne de réglage : libellé, valeur à droite, chevron si elle ouvre quelque chose.
function Row({ label, value, onPress, danger, last }: { label: string; value?: ReactNode; onPress?: () => void; danger?: boolean; last?: boolean }) {
  return (
    <Pressy
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? 'button' : undefined}
      style={({ pressed }) => ({
        minHeight: 52,
        flexDirection: 'row',
        alignItems: 'center',
        gap: 12,
        paddingHorizontal: 16,
        borderBottomWidth: last ? 0 : 1,
        borderBottomColor: C.border,
        opacity: pressed ? 0.7 : 1,
      })}>
      <Text size={16} color={danger ? '#FF4D5E' : C.text} style={{ flex: 1 }}>
        {label}
      </Text>
      {typeof value === 'string' ? (
        <Text size={14} color={C.muted} numberOfLines={1} style={{ maxWidth: '55%' }}>
          {value}
        </Text>
      ) : (
        value
      )}
      {onPress && !danger ? (
        <View style={{ transform: [{ rotate: '-90deg' }] }}>
          <ChevronDown size={16} color={C.muted} />
        </View>
      ) : null}
    </Pressy>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View>
      <SectionLabel>{title}</SectionLabel>
      <View style={{ borderRadius: 20, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, overflow: 'hidden' }}>
        {children}
      </View>
    </View>
  );
}

const euros = (n: number) => (n ? `${n.toFixed(2).replace('.', ',')} € / mois` : 'Gratuit');

export default function ProfileScreen() {
  useScreenName('profil');
  const { connection, disconnect, call } = useApi();
  const player = usePlayer();
  const [editing, setEditing] = useState<string | null>(null);
  const [defaultRate, setDefaultRate] = useState(1);

  useEffect(() => {
    loadPref('rate').then((r) => r && setDefaultRate(Number(r))).catch(() => {});
  }, []);

  const pickRate = async (r: number) => {
    setDefaultRate(r);
    player.setRate(r);
    await savePref('rate', String(r)).catch(() => {});
  };

  const rename = async () => {
    const name = editing?.trim();
    setEditing(null);
    if (!name || name === me.data?.name) return;
    await call('/v1/me', { method: 'PATCH', body: { name } }).catch((e) => Alert.alert('Impossible', e.message));
    me.reload();
  };

  const logout = () =>
    Alert.alert('Se déconnecter ?', 'Tu devras saisir à nouveau l’adresse du serveur et ton jeton.', [
      { text: 'Annuler', style: 'cancel' },
      {
        text: 'Se déconnecter',
        style: 'destructive',
        onPress: async () => {
          await disconnect();
          router.replace('/reglages');
        },
      },
    ]);

  const deleteAccount = () =>
    Alert.alert(
      'Supprimer ton compte ?',
      'Tes épisodes, playlists, enregistrés et jetons seront effacés. C’est définitif.',
      [
        { text: 'Annuler', style: 'cancel' },
        {
          text: 'Supprimer',
          style: 'destructive',
          onPress: () =>
            Alert.alert('Vraiment ?', 'Dernière confirmation : rien ne pourra être récupéré.', [
              { text: 'Annuler', style: 'cancel' },
              {
                text: 'Supprimer définitivement',
                style: 'destructive',
                onPress: async () => {
                  try {
                    await call('/v1/me', { method: 'DELETE' });
                    await disconnect();
                    router.replace('/reglages');
                  } catch (e) {
                    Alert.alert('Suppression impossible', e instanceof Error ? e.message : String(e));
                  }
                },
              },
            ]),
        },
      ],
    );

  const soon = (what: string) => Alert.alert(what, 'Disponible avec la version publique de l’appli.');
  const me = useQuery<Me>('/v1/me');
  const plans = useQuery<Plan[]>('/v1/plans');
  const topup = useQuery<{ tokens: number; price_eur: number }>('/v1/topup');

  useFocusEffect(
    useCallback(() => {
      me.reload();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []),
  );

  const w = me.data?.tokens;
  const renews = w?.renews_on ? new Date(w.renews_on).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' }) : null;

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 8, paddingBottom: 32, gap: 24 }}>
        <Title>{me.data?.name ?? 'Profil'}</Title>
        {me.error ? <ErrorLine message={me.error} onRetry={me.reload} /> : null}

        <View style={{ borderRadius: 24, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, padding: 18, gap: 6 }}>
          <Text size={13} color={C.muted}>
            Formule {me.data?.plan_details.label ?? ''}
          </Text>
          <Text weight="bold" size={44}>
            {w?.total ?? '–'} jeton{(w?.total ?? 0) > 1 ? 's' : ''}
          </Text>
          <Text size={13} color={C.muted} style={{ lineHeight: 19 }}>
            {w ? `${w.monthly} du mois${renews && w.monthly_allowance ? ` (${w.monthly_allowance} le ${renews})` : ''} · ${w.extra} offert${w.extra > 1 ? 's' : ''} ou acheté${w.extra > 1 ? 's' : ''}` : ''}
          </Text>
          <Text size={13} color={C.muted}>
            1 jeton = {w?.minutes_per_token ?? 5} minutes de podcast
          </Text>
        </View>

        <View>
          <SectionLabel>Formules</SectionLabel>
          <View style={{ gap: 10 }}>
            {(plans.data ?? []).map((p) => {
              const current = p.id === me.data?.plan;
              return (
                <View
                  key={p.id}
                  style={{ borderRadius: 20, borderWidth: 1, borderColor: current ? C.text : C.line, padding: 16, gap: 4 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                    <Text weight="semibold" size={17}>
                      {p.label}
                      {current ? ' · ta formule' : ''}
                    </Text>
                    <Text weight="semibold">{euros(p.price_eur)}</Text>
                  </View>
                  <Text size={13} color={C.muted}>
                    {p.monthly_tokens ? `${p.monthly_tokens} jetons par mois` : '1 jeton offert à l’inscription'} · jusqu’à{' '}
                    {p.max_duration_min >= 60 ? '1 h' : `${p.max_duration_min} min`}
                    {p.premium_voice ? ' · voix premium' : ''}
                  </Text>
                </View>
              );
            })}
            {topup.data ? (
              <Text size={13} color={C.muted}>
                Recharge : {topup.data.tokens} jetons à {topup.data.price_eur.toFixed(2).replace('.', ',')} €. Le paiement
                arrivera avec la version publique.
              </Text>
            ) : null}
          </View>
        </View>

        <Group title="Compte">
          {editing !== null ? (
            <View style={{ minHeight: 52, justifyContent: 'center', paddingHorizontal: 16, borderBottomWidth: 1, borderBottomColor: C.border }}>
              <TextInput
                value={editing}
                onChangeText={setEditing}
                autoFocus
                maxLength={40}
                returnKeyType="done"
                onSubmitEditing={rename}
                onBlur={rename}
                accessibilityLabel="Ton nom"
                style={{ color: C.text, fontFamily: F.regular, fontSize: 16 }}
              />
            </View>
          ) : (
            <Row label="Nom" value={me.data?.name ?? ''} onPress={() => setEditing(me.data?.name ?? '')} />
          )}
          <Row label="Formule" value={me.data?.plan_details.label ?? ''} />
          <Row label="Gérer mon abonnement" onPress={() => soon('Gérer mon abonnement')} />
          <Row label="Acheter des jetons" onPress={() => soon('Acheter des jetons')} last />
        </Group>

        <Group title="Lecture">
          <View style={{ padding: 16, gap: 12 }}>
            <Text size={16}>Vitesse par défaut</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
              {RATES.map((r) => (
                <Chip key={r} label={`${String(r).replace('.', ',')}×`} on={defaultRate === r} onPress={() => pickRate(r)} />
              ))}
            </View>
          </View>
        </Group>

        <Group title="Aide">
          <Row label="Questions fréquentes" onPress={() => router.push('/aide')} />
          <Row
            label="Signaler un problème"
            onPress={() => Alert.alert('Signaler un problème', 'Touche le crayon sur le bord droit de l’écran : ta remarque arrive directement chez nous, avec l’écran où tu étais.')}
            last
          />
        </Group>

        <Group title="Informations légales">
          <Row label="Mentions légales" onPress={() => router.push('/legal/mentions')} />
          <Row label="Conditions d’utilisation" onPress={() => router.push('/legal/cgu')} />
          <Row label="Confidentialité" onPress={() => router.push('/legal/confidentialite')} last />
        </Group>

        <Group title="Bêta">
          <Row label="Serveur" value={connection?.server ?? ''} />
          <Row label="Version" value={`${Constants.expoConfig?.version ?? '1.0.0'} (bêta)`} last />
        </Group>

        <Group title="Session">
          <Row label="Se déconnecter" onPress={logout} danger />
          <Row label="Supprimer mon compte" onPress={deleteAccount} danger last />
        </Group>
      </ScrollView>
    </Screen>
  );
}
