// Aspecto de la carta digital: colores, texturas y tipografías. Lo comparten la carta y su panel de configuración.
const svg = (w, h, body) => `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}'>${body}</svg>`)}")`;
/** Muro de ladrillos que calza consigo mismo; `tones` son los colores de cada pieza y `joint` el de la junta. */
function bricks(tones, joint) {
  const W = 78, H = 25, rows = 8, cols = 4; let out = `<rect width='100%' height='100%' fill='${joint}'/>`;
  for (let r = 0; r < rows; r++) for (let c = -1; c < cols; c++) {
    const n = (r * 7 + ((c + cols) % cols) * 5 + r * c * c) % tones.length, x = c * W + (r % 2 ? W / 2 : 0);
    out += `<rect x='${x + 2}' y='${r * H + 2}' width='${W - 4}' height='${H - 4}' rx='2' fill='${tones[(n + tones.length) % tones.length]}'/>`;
    if (c === -1 && r % 2) out += `<rect x='${x + cols * W + 2}' y='${r * H + 2}' width='${W - 4}' height='${H - 4}' rx='2' fill='${tones[(n + tones.length) % tones.length]}'/>`;
  }
  const grain = `<filter id='g' x='0' y='0' width='100%' height='100%'><feTurbulence type='fractalNoise' baseFrequency='.55 .8' numOctaves='3' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .55 -.12'/></filter>`;
  return svg(W * cols, H * rows, grain + out + `<rect width='100%' height='100%' filter='url(#g)'/>`);
}
const boards = (dark, light, line) => `repeating-linear-gradient(90deg,${line} 0 2px,${dark} 2px 6px,${light} 9px 13px,${dark} 16px 18px)`;
export const TEXTURES = {
  lisa: ['Lisa', () => 'none'],
  ladrillo: ['Ladrillo', () => bricks(['#8A5A40', '#9C6A4C', '#7C4E38', '#A87657', '#91634A', '#B08468', '#84543C'], '#4A3629')],
  ladrillo_blanco: ['Ladrillo blanco', () => bricks(['#ECE8E1', '#E3DED5', '#F3F0EA', '#DDD7CC', '#EFEBE4'], '#C9C2B6')],
  madera: ['Madera oscura', () => boards('#24130A', '#3B2011', '#120904')],
  madera_clara: ['Madera clara', () => boards('#C49A6C', '#D6B083', '#A87F55')],
  pizarra: ['Pizarra', () => svg(320, 320, `<filter id='p' x='0' y='0' width='100%' height='100%'><feTurbulence type='fractalNoise' baseFrequency='.012 .05' numOctaves='4' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .28 -.08'/></filter><rect width='100%' height='100%' fill='#22272B'/><rect width='100%' height='100%' filter='url(#p)'/>`)],
  lino: ['Lino', () => svg(8, 8, `<rect width='8' height='8' fill='#EFE8DC'/><path d='M0 1h8M0 5h8' stroke='#E2D8C7'/><path d='M1 0v8M5 0v8' stroke='#F8F3EA'/>`)],
};
export const FONTS = {
  moderna: ['Moderna', 'Inter', 'Inter:wght@400;500;700;800', 'sans-serif'], elegante: ['Elegante', 'Playfair Display', 'Playfair+Display:wght@500;700;800&family=Inter:wght@400;500;700', 'serif'],
  redonda: ['Redondeada', 'Outfit', 'Outfit:wght@400;600;700;800', 'sans-serif'], condensada: ['Condensada', 'Oswald', 'Oswald:wght@500;600;700&family=Inter:wght@400;500;700', 'sans-serif'],
  artesanal: ['Artesanal', 'Bitter', 'Bitter:wght@500;700;800&family=Inter:wght@400;500;700', 'serif'],
};
export const COVERS = {cuadrada: ['Alta', '1/1'], horizontal: ['Media', '16/10'], baja: ['Baja', '16/7']};
/** Combinaciones listas para partir; después cada color se ajusta por separado. */
export const THEMES = {
  taberna: ['Taberna', {head: '#000000', back: '#1C1410', panel: '#0B0B0D', accent: '#C98A2B', ink: '#FFFFFF', text: '#A8A29E', texture: 'ladrillo', strip: 'madera', font: 'moderna', upper: true, radius: 12}],
  parrilla: ['Parrilla', {head: '#120D0B', back: '#22272B', panel: '#17110F', accent: '#E2602F', ink: '#FFF7F0', text: '#B5A79E', texture: 'pizarra', strip: 'madera', font: 'condensada', upper: true, radius: 8}],
  noche: ['Noche', {head: '#0A0A12', back: '#0F0F1A', panel: '#181826', accent: '#A78BFA', ink: '#FFFFFF', text: '#A5A5BD', texture: 'lisa', strip: 'lisa', font: 'redonda', upper: false, radius: 18}],
  jardin: ['Jardín', {head: '#12261C', back: '#E9EFE6', panel: '#FFFFFF', accent: '#2F7D4F', ink: '#14251B', text: '#5C6B61', texture: 'ladrillo_blanco', strip: 'lisa', font: 'artesanal', upper: false, radius: 16}],
  bistro: ['Bistró', {head: '#FBF7F0', back: '#EFE8DC', panel: '#FFFDF9', accent: '#A4452C', ink: '#2B1D17', text: '#74645A', texture: 'lino', strip: 'lisa', font: 'elegante', upper: false, radius: 6}],
  costa: ['Costa', {head: '#0B2F45', back: '#E6EEF2', panel: '#FFFFFF', accent: '#0E7490', ink: '#0B2F45', text: '#587080', texture: 'lisa', strip: 'madera_clara', font: 'redonda', upper: false, radius: 20}],
};
const luma = hex => { const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
export const contrast = (a, b) => { const [x, y] = [luma(a), luma(b)].sort((m, n) => n - m); return (x + .05) / (y + .05); };
/** Blanco o negro, el que mejor se lea sobre `hex`. */
export const over = hex => contrast(hex, '#FFFFFF') >= contrast(hex, '#111111') ? '#FFFFFF' : '#111111';
export const texture = (name, backdrop) => name === 'foto' ? backdrop ? `url("${backdrop}")` : 'none' : (TEXTURES[name] || TEXTURES.lisa)[1]();

let last = '';
export function applyStyle(s, backdrop) {
  const key = JSON.stringify([s, backdrop]); if (key === last) return; last = key;
  const [, family, href, kind] = FONTS[s.font] || FONTS.moderna, put = (k, v) => document.documentElement.style.setProperty(k, v);
  for (const k of ['head', 'back', 'panel', 'accent', 'ink', 'text']) put(`--c-${k}`, s[k]);
  put('--c-on', over(s.accent)); put('--c-top', over(s.head)); put('--c-r', `${s.radius}px`); put('--c-font', `"${family}",${kind}`); put('--c-body', kind === 'serif' || family === 'Oswald' ? '"Inter",system-ui,sans-serif' : `"${family}",system-ui,sans-serif`);
  put('--c-case', s.upper ? 'uppercase' : 'none'); put('--c-ratio', (COVERS[s.cover] || COVERS.cuadrada)[1]);
  put('--c-tex', texture(s.texture, backdrop)); put('--c-tex-size', s.texture === 'foto' ? 'cover' : 'auto'); put('--c-strip', texture(s.strip));
  document.documentElement.style.background = s.back;
  let link = document.querySelector('#fuente'); if (!link) { link = document.createElement('link'); link.id = 'fuente'; link.rel = 'stylesheet'; document.head.append(link); }
  const url = `https://fonts.googleapis.com/css2?family=${href}&display=swap`; if (link.href !== url) link.href = url;
}
