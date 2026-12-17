// Créer : sujet, durée, niveau, format, voix, rythme, ton, qualité, puis génération.
import { useAudioPlayer } from 'expo-audio';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Modal, Pressable, ScrollView, Switch, TextInput, View } from 'react-native';

import { EpisodeRow } from '@/components/EpisodeCard';
import { ChevronDown, Close, Play } from '@/components/icons';
import { Chip, ErrorLine, IconButton, PrimaryButton, Screen, SectionLabel, Text } from '@/components/ui';
import { ApiError, useApi, useQuery, type Card, type Me } from '@/lib/api';
import { useCatalog } from '@/lib/catalog';
import { useScreenName } from '@/lib/feedback';
import { C, F, categoryColor } from '@/lib/theme';
import { feel } from '@/lib/haptics';

const DURATIONS: [number, string, string][] = [
  [3, '3', 'min'],
  [5, '5', 'min'],
  [10, '10', 'min'],
  [20, '20', 'min'],
  [30, '30', 'min'],
  [60, '1', 'heure'],
];
const LEVELS = [
  ['debutant', 'Débutant'],
  ['intermediaire', 'Intermédiaire'],
  ['expert', 'Expert'],
] as const;
const PACES = [
  ['pose', 'Posé'],
  ['normal', 'Normal'],
  ['dynamique', 'Dynamique'],
] as const;
const TONES = [
  ['serieux', 'Sérieux'],
  ['complice', 'Complice'],
  ['humoristique', 'Humour'],
  ['chaleureux', 'Chaleureux'],
  ['neutre', 'Neutre'],
  ['passionne', 'Passionné'],
] as const;
// Ordre et libellés de la maquette ; le Duo reste dans le moteur mais n'est plus proposé ici.
const FORMAT_ORDER = ['conference', 'interview_expert', 'debat', 'table_ronde'];
const FORMAT_SHORT: Record<string, [string, string]> = {
  conference: ['Conférence', 'Un intervenant expose'],
  interview_expert: ['Interview', 'Un expert répond'],
  debat: ['Débat', 'Deux camps, un arbitre'],
  table_ronde: ['Table ronde', 'Trois points de vue'],
};
const ROLE_LABELS: Record<string, string> = {
  presentateur: 'Présentateur',
  expert: 'Expert',
  sceptique: 'Sceptique',
  temoin: 'Témoin',
  debutant_curieux: 'Curieux',
  chroniqueur: 'Chroniqueur',
};
const STYLE_FR: Record<string, string> = {
  Bright: 'lumineuse', Upbeat: 'enjouée', Informative: 'informative', Firm: 'ferme', Excitable: 'vive',
  Youthful: 'jeune', Breezy: 'légère', 'Easy-going': 'décontractée', Breathy: 'soufflée', Clear: 'claire',
  Smooth: 'douce', Gravelly: 'rocailleuse', Soft: 'feutrée', Even: 'égale', Mature: 'mûre', Forward: 'directe',
  Friendly: 'amicale', Casual: 'naturelle', Gentle: 'tendre', Lively: 'animée', Knowledgeable: 'savante',
  Warm: 'chaleureuse',
};

type Similar = Card & { score: number };

export default function CreateScreen() {
  useScreenName('creer');
  const params = useLocalSearchParams<{ subject?: string }>();
  const { call, url, authHeaders } = useApi();
  const { formats, voices, categoryLabel } = useCatalog();
  const me = useQuery<Me>('/v1/me');

  const [subject, setSubject] = useState('');
  const [duration, setDuration] = useState(5);
  const [level, setLevel] = useState<string>('debutant');
  const [format, setFormat] = useState('interview_expert');
  const [voicePick, setVoicePick] = useState<Record<number, string>>({});
  const [active, setActive] = useState(0);
  const [advanced, setAdvanced] = useState(false);
  const [pace, setPace] = useState<string | null>(null);
  const [tone, setTone] = useState<string | null>(null);
  const [quality, setQuality] = useState<'standard' | 'premium'>('standard');
  const [isPrivate, setPrivate] = useState(false);
  const [info, setInfo] = useState<{ category: string; similar: Similar[] } | null>(null);
  const [similarOpen, setSimilarOpen] = useState<Similar[] | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sample = useAudioPlayer(null);
  const lastClassified = useRef('');

  useEffect(() => {
    if (params.subject) setSubject(String(params.subject));
  }, [params.subject]);

  // Catégorie et épisodes existants détectés pendant la saisie.
  useEffect(() => {
    const s = subject.trim();
    if (s.length < 4 || s === lastClassified.current) return;
    const t = setTimeout(async () => {
      lastClassified.current = s;
      try {
        setInfo(await call('/v1/classify', { method: 'POST', body: { subject: s } }));
      } catch {
        setInfo(null);
      }
    }, 800);
    return () => clearTimeout(t);
  }, [subject, call]);

  const fmt = formats.find((f) => f.id === format);
  const plan = me.data?.plan_details;
  const wallet = me.data?.tokens;
  const perToken = wallet?.minutes_per_token ?? 5;
  const tokens = Math.max(1, Math.ceil(duration / perToken)) * (quality === 'premium' ? 2 : 1);
  const enough = wallet ? wallet.total >= tokens : true;
  const characters = useMemo(
    () => (fmt?.characters ?? []).map((c, i) => ({ ...c, voice: voicePick[i] ?? c.voice })),
    [fmt, voicePick],
  );
  const activeIdx = Math.min(active, Math.max(0, characters.length - 1));

  const pickFormat = (id: string) => {
    setFormat(id);
    setVoicePick({});
    setActive(0);
  };

  const surprise = async () => {
    try {
      const [idea] = await call<string[]>('/v1/suggestions?n=1');
      if (idea) setSubject(idea);
    } catch {}
  };

  const playSample = (path: string | null) => {
    if (!path) return;
    sample.replace({ uri: url(path), headers: authHeaders });
    sample.play();
  };

  const submit = async (force = false) => {
    setSubmitting(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        subject: subject.trim(),
        duration_min: duration,
        level,
        format,
        voice_quality: quality,
        private: isPrivate,
        force,
      };
      if (pace) body.pace = pace;
      if (tone) body.tone = tone;
      if (Object.keys(voicePick).length) body.characters = characters.map((c) => ({ voice: c.voice }));
      const job = await call<{ id: string }>('/v1/episodes', { method: 'POST', body });
      setSimilarOpen(null);
      me.reload();
      feel('success');
      router.push(`/generation/${job.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.body?.similar) {
        setSimilarOpen(e.body.similar);
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const lockedLabel = (d: number) => {
    if (!plan || d <= plan.max_duration_min) return undefined;
    return d >= 60 ? 'Premium' : 'Plus';
  };

  return (
    <Screen>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 6 }}>
        <IconButton label="Fermer" onPress={() => router.navigate('/')} style={{ backgroundColor: C.raised, borderWidth: 0 }}>
          <Close />
        </IconButton>
        <Pressable onPress={() => router.navigate('/profil')} accessibilityRole="button" style={{ marginRight: 44 }}>
          <Text size={14} color={C.muted}>
            Solde · <Text size={14} weight="semibold">{wallet ? `${wallet.total} jeton${wallet.total > 1 ? 's' : ''}` : '…'}</Text>
          </Text>
        </Pressable>
      </View>

      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 32, gap: 26 }} keyboardShouldPersistTaps="handled">
        <View style={{ gap: 10 }}>
          <Text weight="bold" size={37}>
            Nouvel épisode
          </Text>
          <View style={{ borderRadius: 24, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, padding: 16, gap: 12 }}>
            <TextInput
              value={subject}
              onChangeText={setSubject}
              multiline
              placeholder="De quoi veux-tu entendre parler ?"
              placeholderTextColor="#5E5E5E"
              accessibilityLabel="Sujet de l'épisode"
              style={{ minHeight: 72, color: C.text, fontFamily: F.medium, fontSize: 20, textAlignVertical: 'top' }}
            />
            <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
              <Text size={13} color={C.muted}>
                Catégorie :{' '}
                <Text size={13} weight="semibold" color={info ? categoryColor(info.category) : C.muted}>
                  {info ? categoryLabel(info.category) : '…'}
                </Text>
              </Text>
              <Chip label="Surprends-moi" onPress={surprise} style={{ minHeight: 36 }} />
            </View>
          </View>
          {info?.similar?.length ? (
            <View style={{ borderRadius: 20, borderWidth: 1, borderColor: C.line, padding: 14, gap: 12 }}>
              <Text size={13} color={C.muted}>
                Déjà disponible : écoute-le sans utiliser de jeton
              </Text>
              {info.similar.map((e) => (
                <EpisodeRow key={e.id} e={e} />
              ))}
            </View>
          ) : null}
        </View>

        <View>
          <SectionLabel>Durée</SectionLabel>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {DURATIONS.map(([d, label, sub]) => {
              const lock = lockedLabel(d);
              return (
                <Chip
                  key={d}
                  label={label}
                  sub={lock ? `formule ${lock}` : sub}
                  on={duration === d}
                  disabled={!!lock}
                  onPress={() => setDuration(d)}
                  style={{ width: '31.5%', height: 64, borderRadius: 20 }}
                />
              );
            })}
          </View>
        </View>

        <View>
          <SectionLabel>Niveau</SectionLabel>
          <View style={{ flexDirection: 'row', gap: 8 }}>
            {LEVELS.map(([id, label]) => (
              <Chip key={id} label={label} on={level === id} onPress={() => setLevel(id)} style={{ flex: 1, paddingHorizontal: 6 }} />
            ))}
          </View>
        </View>

        <View>
          <SectionLabel>Format</SectionLabel>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {FORMAT_ORDER.filter((id) => formats.some((f) => f.id === id)).map((id) => {
              const f = formats.find((x) => x.id === id)!;
              const on = format === id;
              return (
                <Pressable
                  key={id}
                  onPress={() => pickFormat(id)}
                  accessibilityRole="button"
                  accessibilityState={{ selected: on }}
                  style={{
                    width: '48.5%',
                    borderRadius: 20,
                    borderWidth: 1,
                    borderColor: on ? C.text : C.line,
                    backgroundColor: on ? C.text : '#121212',
                    padding: 14,
                    gap: 6,
                  }}>
                  <View style={{ flexDirection: 'row', gap: 4 }}>
                    {[0, 1, 2].map((k) => (
                      <View key={k} style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: on ? C.bg : C.text, opacity: k < f.voices ? 1 : 0.2 }} />
                    ))}
                  </View>
                  <Text weight="semibold" size={16} color={on ? C.bg : C.text}>
                    {FORMAT_SHORT[id][0]}
                  </Text>
                  <Text size={12} color={on ? '#333333' : C.muted}>
                    {FORMAT_SHORT[id][1]}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        </View>

        <View>
          <SectionLabel>Voix</SectionLabel>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
            {characters.map((c, i) => (
              <Chip
                key={c.name + i}
                label={`${ROLE_LABELS[c.role] ?? c.role} · ${c.voice}`}
                on={i === activeIdx}
                onPress={() => setActive(i)}
              />
            ))}
          </View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
            {voices.map((v) => {
              const mine = characters[activeIdx]?.voice === v.name;
              const takenBy = characters.findIndex((c) => c.voice === v.name);
              return (
                <Pressable
                  key={v.name}
                  onPress={() => setVoicePick((p) => ({ ...p, [activeIdx]: v.name }))}
                  accessibilityRole="button"
                  accessibilityState={{ selected: mine }}
                  style={{
                    width: 132,
                    borderRadius: 20,
                    borderWidth: 1,
                    borderColor: mine ? C.text : C.border,
                    backgroundColor: '#121212',
                    padding: 12,
                    gap: 6,
                    opacity: takenBy >= 0 && !mine ? 0.45 : 1,
                  }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                    <Text weight="semibold" size={15}>
                      {v.name}
                    </Text>
                    {v.sample ? (
                      <Pressable onPress={() => playSample(v.sample)} accessibilityLabel={`Écouter la voix ${v.name}`} hitSlop={8}>
                        <Play size={14} color={C.text} />
                      </Pressable>
                    ) : null}
                  </View>
                  <Text size={12} color={C.muted}>
                    {v.timbre} · {STYLE_FR[v.style] ?? v.style}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
        </View>

        <View style={{ gap: 18 }}>
          <Pressable
            onPress={() => setAdvanced((a) => !a)}
            accessibilityRole="button"
            style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 6 }}>
            <Text weight="medium">Rythme, ton et qualité de voix</Text>
            <View style={{ transform: [{ rotate: advanced ? '180deg' : '0deg' }] }}>
              <ChevronDown />
            </View>
          </Pressable>
          {advanced ? (
            <>
              <View>
                <SectionLabel>Rythme</SectionLabel>
                <View style={{ flexDirection: 'row', gap: 8 }}>
                  {PACES.map(([id, label]) => (
                    <Chip key={id} label={label} on={pace === id} onPress={() => setPace(pace === id ? null : id)} style={{ flex: 1, paddingHorizontal: 6 }} />
                  ))}
                </View>
              </View>
              <View>
                <SectionLabel>Ton</SectionLabel>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                  {TONES.map(([id, label]) => (
                    <Chip key={id} label={label} on={tone === id} onPress={() => setTone(tone === id ? null : id)} />
                  ))}
                </View>
              </View>
              <View>
                <SectionLabel>Qualité de voix</SectionLabel>
                <View style={{ flexDirection: 'row', gap: 8 }}>
                  <Chip label="Standard" on={quality === 'standard'} onPress={() => setQuality('standard')} style={{ flex: 1 }} />
                  <Chip
                    label="Premium"
                    sub={plan?.premium_voice ? 'compte double' : 'formule Premium'}
                    on={quality === 'premium'}
                    disabled={!plan?.premium_voice}
                    onPress={() => setQuality('premium')}
                    style={{ flex: 1, height: 52 }}
                  />
                </View>
              </View>
            </>
          ) : null}
        </View>

        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <View style={{ flex: 1, gap: 2 }}>
            <Text weight="medium">Garder privé</Text>
            <Text size={12} color={C.muted}>
              Sinon, l'épisode est publié dans le feed.
            </Text>
          </View>
          <Switch value={isPrivate} onValueChange={setPrivate} trackColor={{ true: C.text, false: C.line }} thumbColor={isPrivate ? C.bg : C.muted} />
        </View>

        {error ? <ErrorLine message={error} /> : null}
        {!enough ? <ErrorLine message={`Il te faut ${tokens} jeton${tokens > 1 ? 's' : ''}, il t'en reste ${wallet?.total ?? 0}.`} /> : null}

        <PrimaryButton
          label="Générer l'épisode"
          onPress={() => submit(false)}
          loading={submitting}
          disabled={subject.trim().length < 3 || !enough}
          right={
            <View style={{ height: 44, paddingHorizontal: 14, borderRadius: 22, backgroundColor: C.bg, justifyContent: 'center' }}>
              <Text weight="semibold" size={14}>
                {tokens} jeton{tokens > 1 ? 's' : ''}
              </Text>
            </View>
          }
        />
        <Text size={12} color={C.muted} style={{ textAlign: 'center' }}>
          Contenu généré par intelligence artificielle. Un épisode raté te rend tes jetons.
        </Text>
      </ScrollView>

      <Modal visible={!!similarOpen} transparent animationType="slide" onRequestClose={() => setSimilarOpen(null)}>
        <View style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.6)' }}>
          <View style={{ backgroundColor: C.raised, borderTopLeftRadius: 28, borderTopRightRadius: 28, padding: 20, paddingBottom: 36, gap: 16 }}>
            <Text weight="bold" size={24}>
              Ce sujet existe déjà
            </Text>
            <Text color={C.muted}>Écoute-le sans utiliser de jeton, ou crée ta propre version.</Text>
            {similarOpen?.map((e) => (
              <Pressable key={e.id} onPress={() => setSimilarOpen(null)}>
                <EpisodeRow e={e} />
              </Pressable>
            ))}
            <PrimaryButton label="Créer ma version" onPress={() => submit(true)} loading={submitting} />
            <Pressable onPress={() => setSimilarOpen(null)} style={{ alignItems: 'center', padding: 8 }} accessibilityRole="button">
              <Text color={C.muted}>Annuler</Text>
            </Pressable>
          </View>
        </View>
      </Modal>
    </Screen>
  );
}
