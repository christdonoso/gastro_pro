// Núcleo sin dependencias: plantillas seguras, actualización parcial del DOM, API, hojas y formularios.
class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const part = v => v == null || v === false || v === true ? '' : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(part).join('') : esc(v);
export const html = (s, ...v) => new Raw(s.reduce((a, x, i) => a + x + (i < v.length ? part(v[i]) : ''), ''));
export const raw = s => new Raw(s);
export const $ = (q, el = document) => el.querySelector(q);

const P = {
  gift: 'M3 8h18v4H3zM5 12v9h14v-9M12 8v13M12 8C10 2 5 4 7 7c1 1 3 1 5 1zM12 8c2-6 7-4 5-1-1 1-3 1-5 1z',
  home: 'M3 11l9-8 9 8M5 9.5V21h14V9.5M10 21v-6h4v6', table: 'M3 8h18M5 8v12M19 8v12M8 8V5h8v3', phone: 'M8 2h8a2 2 0 012 2v16a2 2 0 01-2 2H8a2 2 0 01-2-2V4a2 2 0 012-2zM11 18.5h2',
  pot: 'M4 10h16v6a4 4 0 01-4 4H8a4 4 0 01-4-4zM2 12h2M20 12h2M9 6c0-1 1-1 1-2.500M14 6c0-1 1-1 1-2.500', cal: 'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4', bag: 'M6 8h12l1 13H5zM9 8V6a3 3 0 016 0v2',
  cash: 'M3 6h18v12H3zM12 15a3 3 0 100-6 3 3 0 000 6M6 9v.01M18 15v.01', doc: 'M6 2h9l4 4v16H6zM14 2v5h5M9 12h6M9 16h6', book: 'M4 5a2 2 0 012-2h14v16H6a2 2 0 00-2 2zM4 21V5M8 7h8', box: 'M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10',
  truck: 'M2 6h12v11H2zM14 10h4l4 4v3h-8M6 20a2 2 0 100-4 2 2 0 000 4M18 20a2 2 0 100-4 2 2 0 000 4', users: 'M9 11a4 4 0 100-8 4 4 0 000 8M2 21c0-4 3-6 7-6s7 2 7 6M16 3.500a4 4 0 010 7M18 15c2.500.700 4 2.800 4 6',
  chart: 'M4 3v18h17M8 16v-5M13 16V7M18 16v-8', heart: 'M12 21C5 15.500 3 12 3 8.500A4.500 4.500 0 0112 7a4.500 4.500 0 019 1.500C21 12 19 15.500 12 21z', gear: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-2.82 1.18V21a2 2 0 01-4 0v-.09A1.65 1.65 0 007.18 19.73l-.06.06a2 2 0 01-2.83-2.83l.06-.06a1.65 1.65 0 00-1.18-2.82H3a2 2 0 010-4h.09A1.65 1.65 0 004.27 7.18l-.06-.06a2 2 0 012.83-2.83l.06.06a1.65 1.65 0 002.82-1.18V3a2 2 0 014 0v.09a1.65 1.65 0 002.82 1.18l.06-.06a2 2 0 012.83 2.83l-.06.06a1.65 1.65 0 001.18 2.82H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z',
  tag: 'M3 12V3h9l9 9-9 9zM7.500 7.500v.01', plus: 'M12 5v14M5 12h14', minus: 'M5 12h14', x: 'M6 6l12 12M18 6L6 18', check: 'M4 12.500l5 5L20 6.500', back: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', search: 'M11 18a7 7 0 100-14 7 7 0 000 14M20 20l-4-4',
  clock: 'M12 21a9 9 0 100-18 9 9 0 000 18M12 7v5l3 2', bell: 'M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4', qr: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2M20 14v6h-6M17 17v.01', send: 'M21 3L10 14M21 3l-7 18-4-7-7-4z', edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6', more: 'M5 12v.01M12 12v.01M19 12v.01', fire: 'M12 3c1 4 5 5.500 5 10.500A5 5 0 0112 19a5 5 0 01-5-5.500c0-2 1-3 2-4 .5 1.500 1.500 2 2 2C11.500 8.500 10.500 6 12 3z', split: 'M12 21v-8L5 5M12 13l7-8M5 9V5h4M15 5h4v4',
  card: 'M2 6h20v13H2zM2 10h20M6 15h4', swap: 'M4 8h15l-4-4M20 16H5l4 4', sparkle: 'M12 3l2 6 6 3-6 3-2 6-2-6-6-3 6-3z', alert: 'M12 3l10 18H2zM12 10v5M12 18v.01', wifi: 'M3 3l18 18M5 12a10 10 0 014-2.500M8.500 15.500a5 5 0 017 0M12 19v.01M15 9.500a10 10 0 014 2.500', user: 'M12 11a4 4 0 100-8 4 4 0 000 8M4 21c0-4 3.500-6 8-6s8 2 8 6',
  down: 'M12 4v12M7 11l5 5 5-5M4 20h16', pause: 'M8 5v14M16 5v14', play: 'M7 4l13 8-13 8z', list: 'M8 6h13M8 12h13M8 18h13M3 6v.01M3 12v.01M3 18v.01', print: 'M7 9V3h10v6M7 17H4V9h16v8h-3M7 14h10v7H7z', star: 'M12 3l2.800 6 6.200.700-4.600 4.300 1.300 6.500L12 17.300 6.300 20.500 7.600 14 3 9.700 9.200 9z', chat: 'M4 4h16v13H9l-5 4z', out: 'M10 4H4v16h6M9 12h12M17 8l4 4-4 4',
  insta: 'M7 3h10a4 4 0 014 4v10a4 4 0 01-4 4H7a4 4 0 01-4-4V7a4 4 0 014-4zM12 16a4 4 0 100-8 4 4 0 000 8M17 7v.01',
  chev: 'M6 9l6 6 6-6', fold: 'M11 6l-6 6 6 6M18 6l-6 6 6 6', volume: 'M4 9h4l5-4v14l-5-4H4zM16 9a4 4 0 010 6M18.500 6.500a8 8 0 010 11', mute: 'M4 9h4l5-4v14l-5-4H4zM17 9.500l5 5M22 9.500l-5 5', full: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5', bank: 'M3 9l9-6 9 6zM5 9v9M10 9v9M14 9v9M19 9v9M3 21h18', id: 'M3 5h18v14H3zM8 12a2 2 0 100-4 2 2 0 000 4M5 16c0-2 1.500-2.500 3-2.500s3 .5 3 2.500M14 9h4M14 13h4', image: 'M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 5M15 9v.01', up: 'M12 20V5M5 12l7-7 7 7', lock: 'M6 11h12v10H6zM8 11V7a4 4 0 018 0v4', copy: 'M9 9h11v12H9zM5 15H4V3h11v2', grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z', calc: 'M5 3h14v18H5zM8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01',
  plate: 'M12 21a9 9 0 100-18 9 9 0 000 18M12 16a4 4 0 100-8 4 4 0 000 8', salad: 'M3 12h18a9 9 0 01-18 0zM7 12c-1-4 2-6 4-4 1-4 6-3 5 1 2 0 3 1 2 3', cake: 'M4 21v-8h16v8zM4 17h16M12 13V8M12 5v.01', cocktail: 'M4 4h16l-8 9zM12 13v7M8 21h8', glass: 'M6 3h12l-2 18H8zM7 9h10', eye: 'M2 12c3-5 6-7 10-7s7 2 10 7c-3 5-6 7-10 7s-7-2-10-7M12 15a3 3 0 100-6 3 3 0 000 6', broom: 'M14 3l-4 9M6 12h9l2 9H4zM8 21v-4M12 21v-4',
};
export const ICONS = ['plate', 'salad', 'pot', 'cake', 'cocktail', 'glass', 'fire', 'heart', 'star', 'bag'];
export const icon = n => raw(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n] || P.plate}"/></svg>`);

export const money = n => '$' + Math.round(+n || 0).toLocaleString('es-CL');
export const num = (n, d = 1) => (+n || 0).toLocaleString('es-CL', {maximumFractionDigits: d});
export const amount = (q, u) => u === 'un' ? `${num(q)} un` : Math.abs(q) >= 1000 ? `${num(q / 1000, 2)} ${u === 'g' ? 'kg' : 'L'}` : `${num(q)} ${u}`;
export const time = d => new Date(d).toLocaleTimeString('es-CL', {hour: '2-digit', minute: '2-digit', hour12: false});
export const day = d => (String(d).length === 10 ? new Date(d + 'T12:00') : new Date(d)).toLocaleDateString('es-CL', {weekday: 'short', day: 'numeric', month: 'short'});
export const plural = (n, one, many = one + 's') => `${n} ${+n === 1 ? one : many}`;
export const localDay = (d = new Date()) => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
export const localInput = d => { d = new Date(d); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); };
export const uid = () => Date.now().toString(36) + Array.from(crypto.getRandomValues(new Uint8Array(9)), b => b.toString(36)).join('').slice(0, 16);
export const wa = (phone, text) => `https://wa.me/${phone}?text=${encodeURIComponent(text)}`;
/** Preguntas de un producto (o unidad de combo) con las opciones que admite; `out` marca las agotadas. */
export const asksOf = (p, groups) => (p?.groups || []).map(id => groups.find(g => g.id === id)).filter(Boolean).map(g => ({...g, options: g.options.filter(o => !p.only?.[g.id] || p.only[g.id].includes(o.id)).map(o => ({...o, out: !!p.no?.includes(o.id)}))})).sort((a, b) => b.min - a.min);
export const norm = s => String(s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
let skew = 0;
export const setClock = iso => { skew = new Date(iso) - Date.now(); };
export const mins = (from, to) => Math.max(0, Math.floor(((to ? new Date(to) : Date.now() + skew) - new Date(from)) / 6e4));

/** Minutos con la precuenta en la mesa desde los que hay que ir a cobrar ya. */
export const BILL_LATE = 10;

/** mm:ss (u h:mm:ss) desde un instante, con el reloj del servidor. Los elementos con data-since avanzan solos cada segundo. */
export const elapsed = (from, to) => { const s = Math.max(0, Math.floor(((to ? new Date(to) : Date.now() + skew) - new Date(from)) / 1000)), h = Math.floor(s / 3600), p = n => String(n).padStart(2, '0'); return h ? `${h}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}` : `${p(Math.floor(s / 60))}:${p(s % 60)}`; };
export const since = at => html`<span class="num" data-since="${at}">${elapsed(at)}</span>`;
export const secs = s => s == null ? '—' : s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.round(s % 60)).padStart(2, '0')}`;
setInterval(() => { if (!document.hidden) document.querySelectorAll('[data-since]').forEach(e => { e.textContent = elapsed(e.dataset.since); }); }, 1000);

// --- DOM: reutiliza nodos para no perder foco, scroll ni animaciones ---
function sync(a, b) {
  if (a.nodeType === 3) { if (a.data !== b.data) a.data = b.data; return; }
  if (a.nodeType !== 1) return;
  if (a.hasAttribute('data-keep')) return;
  for (const {name} of [...a.attributes]) if (!b.hasAttribute(name) && !(name === 'open' && a.tagName === 'DETAILS')) a.removeAttribute(name);
  for (const {name, value} of b.attributes) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  if (a.type === 'radio') a.checked = b.checked;
  else if (a.tagName === 'INPUT' && a !== document.activeElement) {
    if (a.type === 'checkbox' || a.type === 'radio') a.checked = b.checked; else if (b.hasAttribute('value') && a.value !== b.value) a.value = b.value;
  }
  children(a, b);
  if (a.tagName === 'SELECT' && a !== document.activeElement) a.value = b.value;
}
const same = (a, b) => a.nodeType === b.nodeType && a.nodeName === b.nodeName && (a.dataset?.key === b.dataset?.key);
function children(from, to) {
  const keyed = new Map();
  for (const c of from.children) if (c.dataset?.key) keyed.set(c.dataset.key, c);
  let cur = from.firstChild;
  for (const n of [...to.childNodes]) {
    const old = n.dataset?.key ? keyed.get(n.dataset.key) : cur && !cur.dataset?.key && same(cur, n) ? cur : null;
    if (old) { if (old === cur) cur = cur.nextSibling; else from.insertBefore(old, cur); sync(old, n); } else from.insertBefore(n, cur);
  }
  while (cur) { const next = cur.nextSibling; cur.remove(); cur = next; }
}
export function render(el, content) {
  const t = document.createElement('template');
  t.innerHTML = part(content);
  children(el, t.content);
}

/** Delegación: data-do="accion" data-id="…" → actions.accion(el, evento). Bloquea dobles toques mientras la acción corre. */
export function bind(root, actions, signal) {
  const run = type => async e => {
    const el = e.target.closest(`[data-${type}]`);
    if (!el || !root.contains(el) || el.disabled || el.classList.contains('busy')) return;
    const fn = actions[el.dataset[type]];
    if (!fn) return;
    if (type === 'submit') e.preventDefault();
    try {
      const out = fn(el, e);
      if (out instanceof Promise) { el.classList.add('busy'); await out; }
    } catch (err) { toast(err.message, true); } finally { el.classList.remove('busy'); }
  };
  root.addEventListener('click', run('do'), {signal});
  root.addEventListener('input', run('input'), {signal});
  root.addEventListener('change', run('change'), {signal});
  root.addEventListener('submit', run('submit'), {signal});
}

// --- Red ---
const csrf = () => document.cookie.match(/csrftoken=([^;]+)/)?.[1] || '';
export const online = {ok: true, on: () => {}};
const setNet = ok => { if (online.ok !== ok) { online.ok = ok; online.on(ok); } };
export async function request(url, opts = {}) {
  let r;
  try { r = await fetch(url, {credentials: 'same-origin', ...opts}); } catch { setNet(false); throw new Error('Sin conexión. Revisa el wifi e intenta de nuevo.'); }
  setNet(true);
  if (r.status === 401) { location.href = '/entrar/'; throw new Error('Tu sesión terminó.'); }
  const data = r.headers.get('content-type')?.includes('json') ? await r.json() : null;
  if (!r.ok) throw new Error(data?.error || 'Algo falló en el servidor. Intenta de nuevo.');
  return data;
}
export const get = (path, params) => request(`/api/${path}${params ? '?' + new URLSearchParams(params) : ''}`);
export const send = (url, data = {}) => request(url, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf()}, body: JSON.stringify(data)});
export const post = (path, data) => send(`/api/${path}`, data);
export const upload = (path, form) => request(`/api/${path}`, {method: 'POST', headers: {'X-CSRFToken': csrf()}, body: form});

/** Pregunta contadores livianos; solo avisa los temas que cambiaron. Se detiene con la pantalla oculta. */
/** Si el sistema se actualizó con la pantalla abierta, la recarga sola en un momento en que nadie la usa. */
const VERSION = import.meta.url.match(/\/static\/(\w+)\//)?.[1];
let touched = Date.now(), told = false;
for (const e of ['pointerdown', 'keydown', 'wheel', 'touchmove']) addEventListener(e, () => { touched = Date.now(); }, {capture: true, passive: true});
function newer(now) {
  if (!now || !VERSION || now === VERSION || sessionStorage.version === now) return; // una sola recarga por versión
  if (/#\/(cocina|barra|entregas)/.test(location.hash)) { if (!told) toast('Hay una versión nueva. Recarga esta pantalla cuando puedas', false, 15000); told = true; return; } // recargar apagaría su sonido
  const using = Date.now() - touched < 8000 || document.querySelector('dialog[open], .cierre, .canvas.editing') || document.activeElement?.matches('input, textarea, select') && document.activeElement.value;
  if (!using) { sessionStorage.version = now; location.reload(); }
}
export function pulse(onChange, every = 2500) {
  let tag = '', last = null, timer;
  const tick = async () => {
    clearTimeout(timer);
    if (!document.hidden || online.awake) {
      try {
        const r = await fetch('/api/pulse', {headers: tag ? {'If-None-Match': tag} : {}, cache: 'no-store'});
        if (r.status === 401) return location.reload();
        setNet(true);
        newer(r.headers.get('X-Version'));
        if (r.status === 200) {
          tag = r.headers.get('ETag') || '';
          const now = await r.json();
          const topics = last ? Object.keys(now).filter(k => now[k] !== last[k]) : [];
          last = now;
          if (topics.length) onChange(topics);
        }
      } catch { setNet(false); }
    }
    timer = setTimeout(tick, online.ok ? every : 5000);
  };
  document.addEventListener('visibilitychange', () => document.hidden || tick());
  tick();
}

// --- Avisos, hojas y formularios ---
let box;
export function toast(text, err = false, ms = err ? 5000 : 2400) {
  if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.setAttribute('role', 'status'); box.popover = 'manual'; document.body.append(box); }
  if (box.showPopover) { if (box.matches(':popover-open')) box.hidePopover(); box.showPopover(); } // siempre sobre la hoja abierta
  let t = [...box.children].find(c => c.dataset.text === text); // el mismo aviso no se apila
  if (t) clearTimeout(t.timer);
  else {
    t = document.createElement('div');
    t.className = 'toast' + (err ? ' err' : '');
    t.dataset.text = text;
    t.innerHTML = icon(err ? 'alert' : 'check').s + `<span>${esc(text)}</span>`;
    box.append(t);
    while (box.children.length > 3) box.firstChild.remove();
  }
  t.timer = setTimeout(() => { t.remove(); if (!box.children.length) box.hidePopover?.(); }, ms);
}
export function sheet({title, sub = '', body, foot = null, wide = false, actions = {}, onclose, ic, tag}) {
  const d = document.createElement('dialog');
  if (wide) d.className = wide === 'big' ? 'wide xl' : 'wide';
  const draw = () => render(d, html`<header>${ic && html`<i class="tile">${icon(ic)}</i>`}<div class="grow"><h2>${title} ${tag}</h2>${sub && html`<p>${typeof sub === 'function' ? sub() : sub}</p>`}</div><button class="btn icon sm" data-do="_close" aria-label="Cerrar">${icon('x')}</button></header>
    <div class="body">${typeof body === 'function' ? body() : body}</div>${foot && html`<footer>${typeof foot === 'function' ? foot() : foot}</footer>`}`);
  const api = {el: d, draw, close: () => d.close()};
  bind(d, {_close: () => d.close(), ...(typeof actions === 'function' ? actions(api) : actions)});
  d.addEventListener('click', e => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientY < r.top || e.clientY > r.bottom || e.clientX < r.left || e.clientX > r.right) d.close(); } });
  d.addEventListener('close', () => { d.remove(); onclose?.(); });
  draw();
  document.body.append(d);
  d.showModal();
  if (matchMedia('(pointer:coarse)').matches) d.querySelector('header button')?.blur();
  return api;
}
export const confirmSheet = (title, text, label = 'Confirmar', danger = true) => new Promise(done => {
  let ok = false;
  sheet({title, body: html`<p>${text}</p>`, foot: html`<button class="btn" data-do="_close">Volver</button><button class="btn ${danger ? 'red' : 'pri'}" data-do="yes">${label}</button>`,
    actions: s => ({yes: () => { ok = true; s.close(); }}), onclose: () => done(ok)});
});
export const opts = (list, value, empty) => html`${empty != null && html`<option value="">${empty}</option>`}${list.map(o => { const [v, l] = Array.isArray(o) ? o : [o.id, o.name]; return html`<option value="${v}" ${String(v) === String(value ?? '') ? raw('selected') : ''}>${l}</option>`; })}`;

const thousands = v => { const s = String(v ?? '').replace(/[^\d-]/g, ''); return s && s !== '-' ? Number(s).toLocaleString('es-CL') : ''; };
/** Un campo. Ancho: por defecto toda la fila; `half` = 1/2, `third` = 1/3. `pre`/`suf` son unidades dentro del campo. */
export function control(f, v) {
  const id = `name="${f.name}"`, req = f.required ? raw('required') : '', width = f.third ? 2 : f.half ? 3 : 6;
  const mode = f.type === 'money' || f.type === 'number' ? 'numeric' : f.type === 'decimal' ? 'decimal' : f.type === 'tel' ? 'tel' : '';
  if (f.type === 'check') return html`<label class="check sw ${f.cls || ''}" style="--w:${width}"><span class="grow">${f.label}${f.hint && html`<small>${f.hint}</small>`}</span><input type="checkbox" ${raw(id)} ${v ? raw('checked') : ''}></label>`;
  if (f.type === 'html') return html`<div style="--w:${width}">${f.body}</div>`;
  const pre = f.pre ?? (f.type === 'money' ? '$' : ''), val = f.type === 'money' ? thousands(v) : v ?? '';
  const inner = f.type === 'select' ? html`<select class="in" ${raw(id)} ${req}>${opts(f.options, v, f.empty)}</select>`
    : f.type === 'textarea' ? html`<textarea class="in" ${raw(id)} ${req} maxlength="${f.max || 400}" placeholder="${f.place || ''}">${v ?? ''}</textarea>`
    : f.type === 'multi' ? html`<div class="opt" data-multi="${f.name}">${f.options.map(o => { const [k, l] = Array.isArray(o) ? o : [o.id, o.name]; return html`<button type="button" data-v="${k}" class="${(v || []).map(String).includes(String(k)) ? 'on' : ''}">${l}</button>`; })}${f.options.length ? '' : html`<span class="small mute">No hay opciones creadas.</span>`}</div>`
    : f.type === 'seg' ? html`<div class="pick">${f.options.map(o => { const [k, l] = Array.isArray(o) ? o : [o.id, o.name]; return html`<label><input type="radio" ${raw(id)} value="${k}" ${String(k) === String(v ?? '') ? raw('checked') : ''}><span>${l}</span></label>`; })}</div>`
    : f.type === 'color' ? html`<div class="pick dots">${f.options.map(k => html`<label title="${k}"><input type="radio" ${raw(id)} value="${k}" ${k === v ? raw('checked') : ''}><span style="background:${k}"></span></label>`)}</div>`
    : html`<span class="ins">${pre && html`<i>${pre}</i>`}<input class="in" ${raw(id)} ${req} type="${{money: 'text', number: 'text', decimal: 'text'}[f.type] || f.type || 'text'}" inputmode="${mode}" ${f.type === 'money' ? raw('data-money') : ''} value="${val}" maxlength="${f.max || 400}" placeholder="${f.place || ''}" autocomplete="${f.auto || 'off'}" ${f.list ? html`list="${f.name}-list"` : ''}>${f.suf && html`<i>${f.suf}</i>`}</span>${f.list && html`<datalist id="${f.name}-list">${f.list.map(x => html`<option value="${x}"></option>`)}</datalist>`}`;
  const tag = raw(['multi', 'seg', 'color'].includes(f.type) ? 'div' : 'label');
  return html`<${tag} class="field ${f.cls || ''}" style="--w:${width}"><span>${f.label}${f.required ? html`<b class="req" title="Obligatorio">*</b>` : ''}</span>${inner}${f.hint && html`<small>${f.hint}</small>`}</${tag}>`;
}
/** Bloque con el mismo aspecto que una sección de formulario, para editores a medida. */
export const block = (ic, title, hint, body, side) => html`<fieldset class="fs"><legend><i>${icon(ic)}</i><span class="grow">${title}${hint && html`<small>${hint}</small>`}</span>${side}</legend><div class="stack" style="gap:12px;min-width:0">${body}</div></fieldset>`;
/** Agrupa campos en secciones: `{section: 'Título', hint, icon, fold}` abre una; `fold` la deja plegada bajo «más datos». */
export function formBody(fields, values = {}) {
  const groups = [];
  for (const f of fields) { if (f.section) groups.push({...f, list: []}); else { if (!groups.length) groups.push({list: []}); groups.at(-1).list.push(f); } }
  return groups.map(g => { const grid = html`<div class="fg">${g.list.map(f => control(f, values[f.name] ?? f.value))}</div>`, head = html`${g.icon && html`<i>${icon(g.icon)}</i>`}<span class="grow">${g.section}${g.hint && html`<small>${g.hint}</small>`}</span>`;
    return g.fold ? html`<details class="fs" ${g.open ? raw('open') : ''}><summary>${head}${icon('chev')}</summary>${grid}</details>` : g.section ? html`<fieldset class="fs"><legend>${head}</legend>${grid}</fieldset>` : grid; });
}
export function readForm(form, fields) {
  const out = {};
  for (const f of fields) {
    if (!f.name || f.type === 'html') continue;
    if (f.type === 'multi') { out[f.name] = [...form.querySelectorAll(`[data-multi="${f.name}"] .on`)].map(b => f.text ? b.dataset.v : +b.dataset.v); continue; }
    const el = form.elements[f.name];
    out[f.name] = f.type === 'check' ? el.checked : f.type === 'money' || f.type === 'number' ? el.value.replace(/[^\d-]/g, '') : f.type === 'decimal' ? el.value.replace(',', '.').trim() : el.value.trim();
  }
  return out;
}
// Montos con separador de miles mientras se escriben, en toda la app.
document.addEventListener('input', e => { const el = e.target; if (!el.matches?.('[data-money]')) return; const end = el.value.length - el.selectionEnd; el.value = thousands(el.value); const p = Math.max(0, el.value.length - end); el.setSelectionRange(p, p); }, true);
/** Formulario en hoja. `save(datos)` puede lanzar error: la hoja queda abierta con lo escrito. */
export function formSheet({title, sub, fields, values = {}, save, label = 'Guardar', wide, extra, remove, intro, ic = 'edit', tag, actions = {}}) {
  const id = 'f' + uid();
  const s = sheet({title, sub, wide, ic, tag,
    body: html`${intro}<form id="${id}" data-submit="save" class="form">${formBody(fields, values)}</form>${extra}`,
    foot: html`${remove && html`<button class="btn red slim" data-do="remove">${icon('trash')}Eliminar</button>`}<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" form="${id}" type="submit" id="${id}b">${label}</button>`,
    actions: s => ({
      ...(typeof actions === 'function' ? actions(s) : actions),
      save: async form => { const b = s.el.querySelector(`#${id}b`); b.classList.add('busy'); try { await save(readForm(form, fields), s); s.close(); } finally { b.classList.remove('busy'); } },
      remove: async () => { if (await confirmSheet('¿Eliminar?', 'Esta acción no se puede deshacer.', 'Eliminar')) { await remove(); s.close(); } },
    })});
  s.el.addEventListener('click', e => { const b = e.target.closest('[data-multi] button'); if (b) b.classList.toggle('on'); });
  s.el.addEventListener('invalid', e => { const d = e.target.closest('details'); if (d) d.open = true; }, true);
  return s;
}

// --- Piezas de pantalla ---
export const empty = (ic, title, text, action) => html`<div class="empty">${icon(ic)}<strong class="strong">${title}</strong><span>${text}</span>${action}</div>`;
export const stat = (label, value, foot, ic, tone = '') => html`<div class="card stat"><div><span class="small mute strong">${label}</span><b class="num">${value}</b><span class="small mute">${foot}</span></div><i class="${tone}">${icon(ic)}</i></div>`;
export const seg = (list, value, action) => html`<div class="seg" role="group">${list.map(([v, l]) => html`<button data-do="${action}" data-v="${v}" class="${String(v) === String(value) ? 'on' : ''}" aria-pressed="${String(v) === String(value)}">${l}</button>`)}</div>`;
/** Descarga una tabla como CSV para Excel, neutralizando fórmulas. */
export function csv(name, rows) {
  const clean = v => { v = String(v ?? ''); if (/^[=+\-@]/.test(v) && !/^-?[\d.,]+$/.test(v)) v = "'" + v; return `"${v.replace(/"/g, '""')}"`; };
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff' + rows.map(r => r.map(clean).join(';')).join('\n')], {type: 'text/csv'}));
  a.download = `${name}-${localDay()}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
export const dates = (from, to) => html`<div class="row dates"><input class="in" type="date" data-change="from" value="${from}" aria-label="Desde"><span class="mute">a</span><input class="in" type="date" data-change="to" value="${to}" aria-label="Hasta"></div>`;
export const table = (heads, rows) => html`<div class="tw"><table><thead><tr>${heads.map(h => html`<th class="${h[0] === '#' ? 'n' : ''}">${h.replace('#', '')}</th>`)}</tr></thead><tbody>${rows}</tbody></table></div>`;
export const ranges = (value, action = 'range') => seg([['today', 'Hoy'], ['week', '7 días'], ['month', 'Mes'], ['30d', '30 días']], value, action);
export function bars(list, label) {
  const max = Math.max(1, ...list.map(x => x.value));
  const every = Math.ceil(list.length / 8);
  return html`<div><div class="chart" role="group" aria-label="${label}">${list.map(x => html`<button type="button" data-tip="${x.label}: ${money(x.value)}" aria-label="${x.label}: ${money(x.value)}"><i style="height:${Math.max(0, x.value) / max * 100}%"></i></button>`)}</div>
    <div class="axis" aria-hidden="true">${list.map((x, i) => html`<span>${i % every ? '' : x.short || x.label}</span>`)}</div></div>`;
}
export const hbars = (rows, fmt = money) => { const max = Math.max(1, ...rows.map(r => r.value)); return html`<div class="stack">${rows.map(r => html`<div class="hb"><div><span>${r.name}</span><span class="strong num">${fmt(r.value)}</span></div><div class="bar"><i style="width:${Math.max(0, r.value) / max * 100}%"></i></div></div>`)}</div>`; };
export function tips() {
  let tip;
  const show = e => { const b = e.target.closest?.('[data-tip]'); if (!b || b.dataset.side && (e.pointerType === 'touch' || e.type === 'focusin' && !b.matches(':focus-visible'))) { tip?.remove(); tip = null; return; } if (!tip) { tip = document.createElement('div'); tip.id = 'tip'; document.body.append(tip); } const r = (b.querySelector('i') || b).getBoundingClientRect(); tip.textContent = b.dataset.tip; tip.className = b.dataset.side ? 'side-tip' : ''; if (b.dataset.side) { tip.style.left = r.right + 'px'; tip.style.top = r.top + r.height / 2 + 'px'; return; } tip.style.left = Math.min(innerWidth - 90, Math.max(90, r.left + r.width / 2)) + 'px'; tip.style.top = r.top + 'px'; };
  document.addEventListener('click', () => { if (tip?.className) { tip.remove(); tip = null; } });
  document.addEventListener('pointerover', show); document.addEventListener('focusin', show);
}
