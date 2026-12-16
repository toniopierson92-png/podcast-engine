// Icônes au trait (pas d'emoji), comme dans la maquette.
import Svg, { Circle, Path, Rect, Text as SvgText } from 'react-native-svg';

import { C } from '@/lib/theme';

type P = { size?: number; color?: string };
const stroke = (color: string) => ({ fill: 'none', stroke: color, strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const });

export const Home = ({ size = 22, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M4 11 12 4l8 7v9H4z" /></Svg>
);
export const Search = ({ size = 22, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Circle cx={11} cy={11} r={6.5} /><Path d="m16 16 4 4" /></Svg>
);
export const Plus = ({ size = 20, color = C.bg }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round"><Path d="M12 5v14M5 12h14" /></Svg>
);
export const ListAdd = ({ size = 20, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M4 6h11M4 11h11M4 16h7M18 13v7M14.5 16.5h7" /></Svg>
);
export const Library = ({ size = 22, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M5 4v16M10 4v16M15 5l4 15" /></Svg>
);
export const User = ({ size = 22, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Circle cx={12} cy={8} r={4} /><Path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6" /></Svg>
);
export const Bookmark = ({ size = 18, color = C.text, filled }: P & { filled?: boolean }) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill={filled ? color : 'none'} stroke={color} strokeWidth={1.8}><Path d="M6 4h12v16l-6-4-6 4z" /></Svg>
);
export const Play = ({ size = 16, color = C.bg }: P) => (
  <Svg width={size} height={size} viewBox="0 0 16 16"><Path d="M4 2v12l10-6z" fill={color} /></Svg>
);
export const Pause = ({ size = 22, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 22 22"><Rect x={5} y={4} width={4} height={14} rx={1} fill={color} /><Rect x={13} y={4} width={4} height={14} rx={1} fill={color} /></Svg>
);
export const Close = ({ size = 20, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round"><Path d="M6 6l12 12M18 6 6 18" /></Svg>
);
export const ChevronDown = ({ size = 20, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"><Path d="m6 9 6 6 6-6" /></Svg>
);
// « 15 » en vrai texte : les chiffres dessinés au trait étaient illisibles en petit.
const Fifteen = ({ color }: { color: string }) => (
  <SvgText x={12} y={15.2} fill={color} stroke="none" fontSize={8.5} fontWeight="700" textAnchor="middle">
    15
  </SvgText>
);
export const Back15 = ({ size = 26, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4" /><Fifteen color={color} /></Svg>
);
export const Fwd15 = ({ size = 26, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M20 12a8 8 0 1 1-2.4-5.7M20 4v4h-4" /><Fifteen color={color} /></Svg>
);
export const Note = ({ size = 20, color = C.text }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" {...stroke(color)}><Path d="M4 20h4L19 9l-4-4L4 16z" /><Path d="m13 7 4 4" /></Svg>
);
export const Check = ({ size = 14, color = C.bg }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={3} strokeLinecap="round" strokeLinejoin="round"><Path d="m5 12 5 5 9-10" /></Svg>
);
