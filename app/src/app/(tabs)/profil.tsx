// Profil : formule, jetons, formules disponibles et réglages de la bêta.
import { router, useFocusEffect } from 'expo-router';
import { useCallback } from 'react';
import { Alert, ScrollView, View } from 'react-native';

import { Chip, ErrorLine, Screen, SectionLabel, Text, Title } from '@/components/ui';
import { useApi, useQuery, type Me, type Plan } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';

const euros = (n: number) => (n ? `${n.toFixed(2).replace('.', ',')} € / mois` : 'Gratuit');

export default function ProfileScreen() {
  useScreenName('profil');
  const { connection, disconnect } = useApi();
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

        <View style={{ gap: 10 }}>
          <SectionLabel>Bêta</SectionLabel>
          <Text size={13} color={C.muted}>
            Serveur : {connection?.server}
          </Text>
          <Text size={13} color={C.muted} style={{ lineHeight: 19 }}>
            Le bouton à droite de l’écran (crayon) note une remarque avec l’écran, l’épisode et la minute en cours.
          </Text>
          <View style={{ flexDirection: 'row' }}>
            <Chip
              label="Changer de serveur"
              onPress={() =>
                Alert.alert('Changer de serveur', 'Tu devras saisir à nouveau l’adresse et le jeton.', [
                  { text: 'Annuler', style: 'cancel' },
                  {
                    text: 'Continuer',
                    onPress: async () => {
                      await disconnect();
                      router.replace('/reglages');
                    },
                  },
                ])
              }
            />
          </View>
        </View>
      </ScrollView>
    </Screen>
  );
}
