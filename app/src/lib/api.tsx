// Client du serveur Ombrevoix : connexion (adresse + jeton), appels et types.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { clearConnection, loadConnection, saveConnection, type Connection } from './config';

export type Card = {
  id: string;
  title: string;
  keyword: string;
  category: string;
  subject: string;
  format: string;
  level: string;
  duration_min: number;
  duration_s: number | null;
  author: { id: string; name: string };
  listens: number;
  saved: boolean;
  position_s: number | null;
  is_public: boolean;
  status: string;
  created_at: number;
  ai_label: string;
  score?: number;
};

export type Chapter = { scene_id: string; kind: string; title: string; start_s: number; end_s: number };
export type Character = { name: string; role: string; voice: string; tone?: string; pace?: string };

export type EpisodeDetail = Card & {
  characters: Character[] | null;
  chapters: Chapter[];
  duration: { actual_s: number; target_s: number } | null;
  verification: { claims_checked?: number; corrected?: number; removed?: number; complete?: boolean } | null;
};

export type Wallet = {
  total: number;
  monthly: number;
  extra: number;
  monthly_allowance: number;
  renews_on: string | null;
  minutes_per_token: number;
};

export type Plan = {
  id?: string;
  label: string;
  price_eur: number;
  monthly_tokens: number;
  max_duration_min: number;
  premium_voice: boolean;
};

export type Me = {
  id: string;
  name: string;
  plan: string;
  tokens: Wallet;
  plan_details: Plan;
  episodes_created: number;
  listening_seconds: number;
};

export type Job = {
  id: string;
  kind: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'refused' | 'cancelled';
  request: Record<string, unknown> & { subject?: string; duration_min?: number; format?: string };
  progress: { t: number; message: string }[];
  error: string | null;
  episode_id: string | null;
  queue_position: number | null;
  tokens: number;
  created_at: number;
};

export type Voice = { name: string; style: string; timbre: string; sample: string | null };
export type Format = {
  id: string;
  label: string;
  description: string;
  characters: Character[];
  voices: number;
};
export type Category = { id: string; label?: string; name?: string; short?: string; episodes: number };
export type Source = { id: string; title: string; url: string };
export type Playlist = {
  id: string;
  name: string;
  count: number;
  category: string | null;
  keyword: string | null;
  contains: boolean;
  created_at: number;
};

export class ApiError extends Error {
  status: number;
  body: any;
  constructor(status: number, message: string, body: any) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

type Api = {
  connection: Connection | null;
  ready: boolean;
  connect: (c: Connection) => Promise<void>;
  disconnect: () => Promise<void>;
  call: <T = any>(path: string, init?: { method?: string; body?: unknown }) => Promise<T>;
  url: (path: string) => string;
  authHeaders: Record<string, string>;
};

const ApiContext = createContext<Api | null>(null);

export function ApiProvider({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState<Connection | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    loadConnection()
      .then(setConnection)
      .finally(() => setReady(true));
  }, []);

  const call = useCallback(
    async <T,>(path: string, init?: { method?: string; body?: unknown }): Promise<T> => {
      if (!connection) throw new ApiError(0, 'Serveur non configuré.', null);
      let res: Response;
      try {
        res = await fetch(connection.server + path, {
          method: init?.method ?? 'GET',
          headers: {
            Authorization: `Bearer ${connection.token}`,
            ...(init?.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
          },
          body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
        });
      } catch {
        throw new ApiError(0, 'Serveur injoignable. Le Mac est-il allumé, sur le même Wi-Fi ?', null);
      }
      const text = await res.text();
      let data: any = null;
      try {
        data = text ? JSON.parse(text) : null;
      } catch {
        data = text;
      }
      if (!res.ok) {
        const detail = typeof data?.detail === 'string' ? data.detail : `Erreur ${res.status}`;
        throw new ApiError(res.status, detail, data);
      }
      return data as T;
    },
    [connection],
  );

  const value = useMemo<Api>(
    () => ({
      connection,
      ready,
      connect: async (c) => {
        await saveConnection(c);
        setConnection({ server: c.server.replace(/\/+$/, ''), token: c.token.trim() });
      },
      disconnect: async () => {
        await clearConnection();
        setConnection(null);
      },
      call,
      url: (path) => (connection ? connection.server + path : path),
      authHeaders: (connection ? { Authorization: `Bearer ${connection.token}` } : {}) as Record<string, string>,
    }),
    [connection, ready, call],
  );

  return <ApiContext.Provider value={value}>{children}</ApiContext.Provider>;
}

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error('ApiProvider manquant');
  return api;
}

// Petit chargeur générique : données, erreur, rechargement.
export function useQuery<T>(path: string | null, deps: unknown[] = []) {
  const { call, connection } = useApi();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const reload = useCallback(async () => {
    if (!path || !connection) return;
    setLoading(true);
    try {
      setData(await call<T>(path));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, call, connection, ...deps]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { data, error, loading, reload, setData };
}
