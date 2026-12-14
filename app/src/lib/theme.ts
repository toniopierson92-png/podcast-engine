// Style « Verre fumé » (piste D) : noir profond, gris neutres, une couleur par catégorie.
export const C = {
  bg: '#050505',
  card: '#141414',
  raised: '#1F1F1F',
  border: '#262626',
  line: '#2E2E2E',
  text: '#F5F5F5',
  muted: '#8C8C8C',
  faint: '#666666',
  danger: '#FF4D4D',
};

export const F = {
  regular: 'Geist_400Regular',
  medium: 'Geist_500Medium',
  semibold: 'Geist_600SemiBold',
  bold: 'Geist_700Bold',
};

// Couleurs des catégories reprises de la maquette ; les nouvelles catégories ont une couleur par défaut.
const CATEGORY_COLORS: Record<string, string> = {
  histoire: '#FF7A00',
  economie: '#4466FF',
  finance: '#FF1F3D',
  geopolitique: '#00C9CF',
  philosophie: '#FF1FA8',
  politique: '#FFFFFF',
  sciences: '#7CFF4F',
  sante: '#3DDC97',
  technologie: '#9B7BFF',
  culture: '#FFC83D',
  societe: '#FF8A65',
  sport: '#29B6F6',
  autres: '#BDBDBD',
};

export function categoryColor(id?: string | null): string {
  return (id && CATEGORY_COLORS[id]) || '#BDBDBD';
}

export const FORMAT_LABELS: Record<string, string> = {
  conference: 'Conférence',
  interview_expert: 'Interview',
  debat: 'Débat',
  table_ronde: 'Table ronde',
  duo_complice: 'Duo',
};

export function formatDuration(seconds?: number | null): string {
  if (!seconds || seconds < 0) return '0:00';
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`;
}

export function formatListens(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1).replace('.', ',')} k`;
  return String(n);
}
