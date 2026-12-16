// Lecteur audio partagé par toute l'appli (mini-lecteur + écran Lecteur).
import { setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { useApi, type Chapter, type EpisodeDetail } from './api';
import { loadPref } from './config';

type Player = {
  episode: EpisodeDetail | null;
  playing: boolean;
  position: number;
  duration: number;
  rate: number;
  chapterIndex: number;
  chapters: Chapter[];
  open: (ep: EpisodeDetail, startAt?: number) => void;
  toggle: () => void;
  seek: (seconds: number) => void;
  skip: (delta: number) => void;
  setRate: (r: number) => void;
};

const PlayerContext = createContext<Player | null>(null);

export function PlayerProvider({ children }: { children: ReactNode }) {
  const { url, authHeaders, call } = useApi();
  const player = useAudioPlayer(null, { updateInterval: 500 });
  const status = useAudioPlayerStatus(player);
  const [episode, setEpisode] = useState<EpisodeDetail | null>(null);
  const [rate, setRateState] = useState(1);
  const pendingSeek = useRef<number | null>(null);
  const lastSaved = useRef(0);

  // Vitesse par défaut choisie dans le Profil.
  useEffect(() => {
    loadPref('rate')
      .then((r) => {
        const n = r ? Number(r) : NaN;
        if (n >= 0.5 && n <= 2) setRateState(n);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    setAudioModeAsync({ playsInSilentMode: true, shouldPlayInBackground: true }).catch(() => {});
  }, []);

  // Reprise à la position mémorisée dès que le nouveau fichier est chargé. La durée change à chaque
  // fichier, même quand isLoaded reste vrai d'un épisode à l'autre : elle sert de déclencheur.
  useEffect(() => {
    if (status.isLoaded && status.duration > 0 && pendingSeek.current !== null) {
      const at = pendingSeek.current;
      pendingSeek.current = null;
      if (at > 1) player.seekTo(at);
    }
  }, [status.isLoaded, status.duration, player]);

  // Position d'écoute envoyée au serveur toutes les 15 secondes et en fin d'épisode.
  useEffect(() => {
    if (!episode || !status.isLoaded) return;
    const pos = status.currentTime;
    const finished = status.didJustFinish;
    if (finished || Math.abs(pos - lastSaved.current) >= 15) {
      lastSaved.current = pos;
      call(`/v1/episodes/${episode.id}/progress`, {
        method: 'PUT',
        body: { position_s: Math.round(pos), completed: !!finished },
      }).catch(() => {});
    }
  }, [status.currentTime, status.didJustFinish, status.isLoaded, episode, call]);

  const open = useCallback(
    (ep: EpisodeDetail, startAt?: number) => {
      if (episode?.id === ep.id) {
        if (!status.playing) player.play();
        return;
      }
      setEpisode(ep);
      lastSaved.current = startAt ?? ep.position_s ?? 0;
      pendingSeek.current = startAt ?? ep.position_s ?? 0;
      player.replace({ uri: url(`/v1/episodes/${ep.id}/audio`), headers: authHeaders, name: ep.title });
      player.setPlaybackRate(rate);
      // Lecture demandée tout de suite : elle démarre dès que le fichier est prêt.
      player.play();
    },
    [episode, player, status.playing, url, authHeaders, rate],
  );

  const chapters = episode?.chapters ?? [];
  const position = status.currentTime || 0;
  const chapterIndex = Math.max(
    0,
    chapters.findIndex((c) => position >= c.start_s && position < c.end_s),
  );

  const value = useMemo<Player>(
    () => ({
      episode,
      playing: status.playing,
      position,
      duration: status.duration || episode?.duration_s || 0,
      rate,
      chapters,
      chapterIndex,
      open,
      toggle: () => (status.playing ? player.pause() : player.play()),
      seek: (s) => player.seekTo(Math.max(0, s)),
      skip: (d) => player.seekTo(Math.max(0, position + d)),
      setRate: (r) => {
        setRateState(r);
        player.setPlaybackRate(r);
      },
    }),
    [episode, status.playing, status.duration, position, rate, chapters, chapterIndex, open, player],
  );

  return <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>;
}

export function usePlayer(): Player {
  const p = useContext(PlayerContext);
  if (!p) throw new Error('PlayerProvider manquant');
  return p;
}
