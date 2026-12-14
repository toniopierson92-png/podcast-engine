// Catalogues chargés une fois : catégories, formats, voix.
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

import { useApi, type Category, type Format, type Voice } from './api';

type Catalog = {
  categories: Category[];
  formats: Format[];
  voices: Voice[];
  categoryLabel: (id?: string | null) => string;
  reload: () => void;
};

const CatalogContext = createContext<Catalog | null>(null);

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { call, connection } = useApi();
  const [categories, setCategories] = useState<Category[]>([]);
  const [formats, setFormats] = useState<Format[]>([]);
  const [voices, setVoices] = useState<Voice[]>([]);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!connection) return;
    call<Category[]>('/v1/categories').then(setCategories).catch(() => {});
    call<Format[]>('/v1/formats').then(setFormats).catch(() => {});
    call<Voice[]>('/v1/voices').then(setVoices).catch(() => {});
  }, [connection, call, tick]);

  const labels = Object.fromEntries(categories.map((c) => [c.id, c.label ?? c.name ?? c.id]));
  return (
    <CatalogContext.Provider
      value={{
        categories,
        formats,
        voices,
        categoryLabel: (id) => (id ? (labels[id] ?? id) : ''),
        reload: () => setTick((t) => t + 1),
      }}>
      {children}
    </CatalogContext.Provider>
  );
}

export function useCatalog(): Catalog {
  const c = useContext(CatalogContext);
  if (!c) throw new Error('CatalogProvider manquant');
  return c;
}
