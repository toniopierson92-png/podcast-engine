// Génération : file d'attente, 7 étapes, puis « Écouter maintenant ». Couleurs neutres, comme demandé.
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { Check, ChevronDown } from '@/components/icons';
import { ErrorLine, IconButton, PrimaryButton, Screen, Text } from '@/components/ui';
import { useApi, type Job } from '@/lib/api';
import { useScreenName } from '@/lib/feedback';
import { C, FORMAT_LABELS } from '@/lib/theme';
import { feel } from '@/lib/haptics';
import Animated, { Easing, useAnimatedStyle, useSharedValue, withRepeat, withTiming, ZoomIn } from 'react-native-reanimated';

// Étapes affichées, reconnues dans les messages du moteur.
const STEPS: [string, string][] = [
  ['Plan d’enquête', 'plan d'],
  ['Recherches sur le web', 'Recherches'],
  ['Dossier de fond', 'Dossier de fond'],
  ['Écriture du script', 'Écriture du script'],
  ['Vérification des faits', 'Vérification des faits'],
  ['Voix', 'Synthèse vocale'],
  ['Montage et export', 'Montage'],
];

// Point de l'étape en cours qui respire.
function Pulse() {
  const k = useSharedValue(0.6);
  useEffect(() => {
    k.value = withRepeat(withTiming(1, { duration: 700 }), -1, true);
  }, [k]);
  const a = useAnimatedStyle(() => ({ transform: [{ scale: k.value }], opacity: k.value }));
  return <Animated.View style={[{ width: 10, height: 10, borderRadius: 5, backgroundColor: C.text }, a]} />;
}

function stepIndex(job: Job | null): number {
  if (!job) return -1;
  let idx = -1;
  for (const p of job.progress) {
    const m = p.message.replace(/^▶\s*/, '');
    STEPS.forEach(([, key], i) => {
      if (m.includes(key)) idx = Math.max(idx, i);
    });
  }
  return idx;
}

export default function GenerationScreen() {
  useScreenName('generation');
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useApi();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const j = await call<Job>(`/v1/jobs/${id}`);
        if (!alive) return;
        setJob((prev) => {
          if (prev && prev.status !== j.status) feel(j.status === 'done' ? 'success' : ['failed', 'refused'].includes(j.status) ? 'warning' : 'select');
          return j;
        });
        setError(null);
        if (j.status === 'queued' || j.status === 'running') timer = setTimeout(tick, 2000);
      } catch (e) {
        if (!alive) return;
        setError(e instanceof Error ? e.message : String(e));
        timer = setTimeout(tick, 4000);
      }
    };
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [id, call]);

  const current = stepIndex(job);
  const done = job?.status === 'done';
  const failed = job && ['failed', 'refused', 'cancelled'].includes(job.status);
  const pct = done ? 100 : Math.max(0, Math.round(((current + 0.5) / STEPS.length) * 100));
  // Le pourcentage et la barre avancent en douceur au lieu de sauter d'une étape à l'autre.
  const progress = useSharedValue(0);
  const [shownPct, setShownPct] = useState(0);
  useEffect(() => {
    progress.value = withTiming(pct, { duration: 900, easing: Easing.out(Easing.cubic) });
    const from = shownPct;
    const start = Date.now();
    const t = setInterval(() => {
      const k = Math.min(1, (Date.now() - start) / 900);
      setShownPct(Math.round(from + (pct - from) * (1 - Math.pow(1 - k, 3))));
      if (k >= 1) clearInterval(t);
    }, 30);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pct]);
  const barStyle = useAnimatedStyle(() => ({ width: `${progress.value}%` }));

  const status = !job
    ? 'Chargement…'
    : done
      ? 'Prêt'
      : failed
        ? job.status === 'refused'
          ? 'Sujet refusé'
          : job.status === 'cancelled'
            ? 'Annulé'
            : 'Échec'
        : job.status === 'queued'
          ? `Place ${job.queue_position ?? 1} dans la file`
          : 'En préparation';
  const lastInfo = job?.progress.filter((p) => !p.message.startsWith('▶')).slice(-1)[0]?.message.trim();
  const req = job?.request ?? {};
  const d = Number(req.duration_min ?? 0);

  return (
    <Screen edges={['top', 'bottom']}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 6 }}>
        <IconButton label="Réduire" onPress={() => router.back()} style={{ backgroundColor: C.raised, borderWidth: 0 }}>
          <ChevronDown />
        </IconButton>
        <Text size={14} color={C.muted} style={{ marginRight: 44 }}>
          {status}
        </Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, gap: 22 }}>
        <View style={{ height: 200, borderRadius: 28, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, overflow: 'hidden', justifyContent: 'flex-end', padding: 18 }}>
          <Text size={13} color={C.muted} style={{ position: 'absolute', left: 18, top: 16 }}>
            {d >= 60 ? '1 h' : `${d} min`} · {FORMAT_LABELS[String(req.format)] ?? ''}
          </Text>
          <Text weight="bold" size={96} style={{ lineHeight: 100 }}>
            {shownPct}%
          </Text>
          <View style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 4, backgroundColor: C.line }}>
            <Animated.View style={[{ height: 4, backgroundColor: C.text }, barStyle]} />
          </View>
        </View>
        <View style={{ gap: 4 }}>
          <Text weight="semibold" size={20}>
            {String(req.subject ?? '')}
          </Text>
          <Text size={13} color={C.muted}>
            {job ? `${job.tokens} jeton${job.tokens > 1 ? 's' : ''}` : ''}
          </Text>
        </View>
        <View style={{ gap: 14 }}>
          {STEPS.map(([label], i) => {
            const isDone = done || i < current;
            const isActive = !done && !failed && i === current;
            return (
              <View key={label} style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
                <View
                  style={{
                    width: 22,
                    height: 22,
                    borderRadius: 11,
                    borderWidth: 1.5,
                    borderColor: isDone || isActive ? C.text : '#3A3A3A',
                    backgroundColor: isDone ? C.text : 'transparent',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}>
                  {isDone ? (
                    <Animated.View entering={ZoomIn.springify().damping(12)}>
                      <Check />
                    </Animated.View>
                  ) : isActive ? (
                    <Pulse />
                  ) : null}
                </View>
                <Text size={15} color={isDone || isActive ? C.text : '#6A6A6A'} style={{ flex: 1 }}>
                  {label}
                </Text>
                {isActive && lastInfo ? (
                  <Text size={12} color={C.muted} numberOfLines={1} style={{ maxWidth: 150 }}>
                    {lastInfo}
                  </Text>
                ) : null}
              </View>
            );
          })}
        </View>
        {error ? <ErrorLine message={error} /> : null}
        {failed ? (
          <ErrorLine message={`${job!.error ?? 'La génération a échoué.'} Tes jetons t'ont été rendus.`} />
        ) : null}
        {done && job?.episode_id ? (
          <PrimaryButton label="Écouter maintenant" onPress={() => router.replace(`/lecteur/${job.episode_id}`)} />
        ) : !failed ? (
          <Text size={13} color={C.muted} style={{ lineHeight: 19 }}>
            Tu peux quitter cet écran : l'épisode continue de se préparer et t'attendra dans ta Bibliothèque.
            Si la génération échoue, tes jetons te sont rendus.
          </Text>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
