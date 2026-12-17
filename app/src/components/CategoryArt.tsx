// Illustrations dessinées des catégories qui n'ont pas encore d'image de la maquette : aplats de la couleur
// de la catégorie, cernés de noir, dans l'esprit des images existantes. À remplacer par de vraies images
// quand elles existeront (il suffit d'ajouter le fichier dans assets/categories/).
import Svg, { Circle, Ellipse, G, Path, Rect } from 'react-native-svg';

const INK = '#0B0B0B';

function shade(hex: string, k: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (s: number) => Math.max(0, Math.min(255, Math.round(((n >> s) & 255) * k)));
  return `#${((ch(16) << 16) | (ch(8) << 8) | ch(0)).toString(16).padStart(6, '0')}`;
}

export function hasCategoryArt(id: string): boolean {
  return id in ART;
}

export function CategoryArt({ id, color }: { id: string; color: string }) {
  const draw = ART[id];
  if (!draw) return null;
  return (
    <Svg width="100%" height="100%" viewBox="-5 -5 110 110">
      <G stroke={INK} strokeWidth={2.2} strokeLinejoin="round" strokeLinecap="round">
        {draw(color, shade(color, 0.7), shade(color, 1.25))}
      </G>
    </Svg>
  );
}

type Draw = (c: string, dark: string, light: string) => React.ReactNode;

const ART: Record<string, Draw> = {
  // Fiole d'Erlenmeyer qui bouillonne.
  sciences: (c, d, l) => (
    <>
      <Path d="M40 12h20v6h-3v20l22 40c3 6-1 12-8 12H29c-7 0-11-6-8-12l22-40V18h-3z" fill={d} />
      <Path d="M30 66h40l7 13c2 4-1 8-5 8H28c-4 0-7-4-5-8z" fill={c} />
      <Circle cx={44} cy={74} r={4} fill={l} />
      <Circle cx={56} cy={79} r={3} fill={l} />
      <Circle cx={52} cy={52} r={3} fill={c} />
      <Circle cx={57} cy={40} r={2.2} fill={c} />
    </>
  ),
  // Cœur et croix médicale.
  sante: (c, d, l) => (
    <>
      <Path d="M50 88C20 68 8 52 10 35c2-14 16-22 28-16 5 2 9 6 12 11 3-5 7-9 12-11 12-6 26 2 28 16 2 17-10 33-40 53z" fill={c} />
      <Path d="M50 88C35 78 25 70 18 60" fill="none" stroke={d} strokeWidth={3} />
      <Path d="M44 34h12v12h12v12H56v12H44V58H32V46h12z" fill={l} />
    </>
  ),
  // Microprocesseur.
  technologie: (c, d, l) => (
    <>
      {[30, 42, 54, 66].map((x) => (
        <G key={x}>
          <Rect x={x} y={8} width={5} height={14} rx={2} fill={d} />
          <Rect x={x} y={78} width={5} height={14} rx={2} fill={d} />
          <Rect x={8} y={x} width={14} height={5} rx={2} fill={d} />
          <Rect x={78} y={x} width={14} height={5} rx={2} fill={d} />
        </G>
      ))}
      <Rect x={20} y={20} width={60} height={60} rx={8} fill={c} />
      <Rect x={34} y={34} width={32} height={32} rx={4} fill={d} />
      <Path d="M42 44h16M42 50h10M42 56h16" stroke={l} strokeWidth={3} />
    </>
  ),
  // Palette de peintre et pinceau.
  culture: (c, d, l) => (
    <>
      <Path d="M50 12C24 12 8 30 10 52c2 20 18 34 36 34 8 0 10-6 7-11-3-6 1-11 8-11h12c10 0 17-7 17-17C90 26 72 12 50 12z" fill={c} />
      <Ellipse cx={46} cy={70} rx={6} ry={5} fill="#121212" />
      <Circle cx={30} cy={46} r={7} fill={d} />
      <Circle cx={38} cy={28} r={7} fill={l} />
      <Circle cx={58} cy={24} r={7} fill={d} />
      <Circle cx={74} cy={36} r={7} fill={l} />
      <Path d="M88 70 62 96" stroke={INK} strokeWidth={7} />
      <Path d="M88 70 62 96" stroke={d} strokeWidth={4} />
    </>
  ),
  // Trois personnes côte à côte.
  societe: (c, d, l) => (
    <>
      <Circle cx={24} cy={38} r={10} fill={d} />
      <Path d="M6 84c0-16 8-28 18-28s18 12 18 28z" fill={d} />
      <Circle cx={76} cy={38} r={10} fill={d} />
      <Path d="M58 84c0-16 8-28 18-28s18 12 18 28z" fill={d} />
      <Circle cx={50} cy={32} r={13} fill={c} />
      <Path d="M26 90c0-20 10-34 24-34s24 14 24 34z" fill={c} />
      <Path d="M44 30a2 2 0 0 0 0 .1M56 30a2 2 0 0 0 0 .1" stroke={INK} strokeWidth={3} />
      <Path d="M45 38c3 3 7 3 10 0" fill="none" stroke={l} />
    </>
  ),
  // Ballon de foot.
  sport: (c, d, l) => (
    <>
      <Circle cx={50} cy={50} r={40} fill={c} />
      <Path d="M50 34l14 10-5 17H41l-5-17z" fill={INK} />
      <Path d="M50 34V12M64 44l20-8M59 61l12 19M41 61 29 80M36 44l-20-8" fill="none" />
      <Path d="M38 13l12-1 12 1-12 9zM84 36l5 12-1 13-9-10zM71 80l-10 8-12 2 4-12zM29 80 21 70l-9-8 13-1zM16 36l7-10 9-8 1 14z" fill={d} />
      <Path d="M30 26c6-5 12-7 18-7" fill="none" stroke={l} strokeWidth={3} />
    </>
  ),
  // Éclats et formes en vrac.
  autres: (c, d, l) => (
    <>
      <Path d="M36 14l6 16 16 6-16 6-6 16-6-16-16-6 16-6z" fill={c} />
      <Circle cx={72} cy={30} r={12} fill={d} />
      <Rect x={52} y={56} width={30} height={30} rx={6} fill={c} transform="rotate(14 67 71)" />
      <Path d="M18 66l18 26H0z" fill={l} transform="translate(8 -4)" />
    </>
  ),
};
