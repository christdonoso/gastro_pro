import {$, bind, empty, get, html, icon, online, post, pulse, render, sheet, tips, opts, readForm} from './core.js';

export const me = JSON.parse($('#me').textContent);
export const config = JSON.parse($('#config').textContent);
export const can = (...caps) => caps.some(c => me.caps.includes(c));
export const bus = new EventTarget();
export const badges = {};

// [grupo, icono, secciones]. El primero no se pliega.
const VIEWS = [
  ['', '', [['inicio', 'Inicio', 'home', []]]],
  ['Servicio', 'table', [['salon', 'Salón', 'table', ['floor', 'charge', 'cash']], ['comandero', 'Comandero', 'phone', ['floor', 'charge', 'cash']], ['mostrador', 'Mostrador', 'bag', ['floor']], ['reservas', 'Reservas', 'cal', ['floor', 'cash']]]],
  ['Caja y ventas', 'cash', [['caja', 'Caja', 'cash', ['cash']], ['ventas', 'Ventas', 'doc', ['cash', 'finance']], ['finanzas', 'Finanzas', 'chart', ['finance']], ['clientes', 'Clientes', 'heart', ['crm']]]],
  ['Monitores', 'pot', [['cocina', 'Monitor de cocina', 'pot', ['kitchen', 'floor']], ['barra', 'Monitor de barra', 'cocktail', ['kitchen', 'floor']], ['entregas', 'Monitor de salón', 'bell', ['floor']]]],
  ['Carta y bodega', 'book', [['carta', 'Carta y recetas', 'book', ['menu']], ['bodega', 'Bodega', 'box', ['stock', 'stock_ops']], ['compras', 'Compras', 'truck', ['purchasing']]]],
  ['Equipo', 'users', [['equipo', 'Equipo', 'users', []], ['usuarios', 'Usuarios y roles', 'id', ['admin']], ['perfil', 'Mi perfil', 'user', []], ['ajustes', 'Configuración', 'gear', []]]],
].map(([t, ic, l]) => [t, ic, l.filter(v => !v[3].length || can(...v[3]))]).filter(g => g[2].length);
const FLAT = VIEWS.flatMap(g => g[2]);
const PHONE = matchMedia('(max-width:860px)'); // en el teléfono, el comandero reemplaza al plano del salón
const FIRST = {GARZON: ['comandero', 'mostrador', 'reservas', 'equipo'], BARRA: ['barra', 'comandero', 'bodega', 'mostrador'], COCINA: ['cocina', 'bodega', 'equipo', 'inicio'], CAJA: ['comandero', 'caja', 'ventas', 'mostrador'], BODEGA: ['bodega', 'compras', 'inicio', 'equipo']}[me.role] || ['inicio', 'comandero', 'cocina', 'caja'];
const tabs = FIRST.map(id => FLAT.find(v => v[0] === id)).filter(Boolean);
const start = () => tabs[0][0] === 'comandero' && !PHONE.matches ? 'salon' : tabs[0][0];

let current = null, route = '';
const go = id => { location.hash = '#/' + id; };
export const navigate = go;

const RAIL = ['salon', 'comandero', 'mostrador', 'cocina', 'barra', 'entregas']; // pantallas de operación: menú angosto para dar espacio
const SHORT = {salon: 'Salón', cocina: 'Cocina', barra: 'Barra', entregas: 'Retiro'};
const badge = id => badges[id] ? html`<span class="dot">${badges[id]}</span>` : '';

/** Menú lateral de cada persona: grupos abiertos y ancho. Hasta que elija un ancho, se angosta solo en las pantallas de operación. */
const MENU = `menu.${me.id}`, GROUPS = VIEWS.map(g => g[0]).filter(Boolean);
let menu = {}, peek = ''; // peek: grupo de la pantalla actual, abierto solo mientras se usa
try { menu = JSON.parse(localStorage[MENU]) || {}; } catch { /* primera vez */ }
const shown = new Set(Array.isArray(menu.open) ? menu.open : FLAT.length <= 10 ? GROUPS : GROUPS.slice(0, 2));
const isOpen = t => !t || shown.has(t) || peek === t;
const slim = () => menu.slim ?? RAIL.includes(route);
const keep = () => { try { localStorage[MENU] = JSON.stringify({...menu, open: [...shown]}); } catch { /* sin almacenamiento: dura hasta cerrar */ } };
const tip = (text, on = slim()) => on ? html`data-tip="${text}" data-side="1"` : '';
const link = v => html`<a class="nav ${v[0] === route ? 'on' : ''}" href="#/${v[0]}" ${v[0] === route ? html`aria-current="page"` : ''} ${tip(v[1])}>${icon(v[2])}<span>${v[1]}</span>${badge(v[0])}</a>`;

/** Deja a la vista lo que se acaba de abrir, cuando termina de desplegarse. */
const reveal = q => setTimeout(() => $('#side').querySelector(q)?.scrollIntoView({block: 'nearest', behavior: 'smooth'}), 240);

export function drawShell() {
  $('#app').classList.toggle('rail', slim());
  render($('#side'), html`<div class="logo"><b>${icon('plate')}</b><span>${config.restaurant_name}<small>Gestión inteligente</small></span></div>
    <div class="menu">${VIEWS.map(([t, ic, all]) => { const l = all.filter(v => v[0] !== 'ajustes'), open = isOpen(t); return !l.length ? '' : !t ? l.map(link) : html`<section class="mg ${open ? '' : 'shut'} ${l.some(v => v[0] === route) ? 'here' : ''}" data-key="g${t}"><button class="mh" data-do="fold" data-v="${t}" aria-expanded="${open}" ${tip(open ? `Ocultar ${t}` : t)}><i>${icon(ic)}</i><span>${t}</span>${!open && l.some(v => badges[v[0]]) ? html`<b class="dot bare" role="img" aria-label="Con avisos"></b>` : ''}${icon('chev')}</button><div class="mb"><div>${l.map(link)}</div></div></section>`; })}</div>
    <div class="pin">${link(['ajustes', 'Configuración', 'gear'])}<button class="nav" data-do="slim" aria-expanded="${!slim()}" ${tip('Mostrar el menú completo')}>${icon('fold')}<span>Contraer menú</span></button></div>`);
  $('#gear').innerHTML = icon('gear');
  render($('#tabs'), html`${tabs.map(v => html`<button data-do="go" data-id="${v[0]}" class="${v[0] === route ? 'on' : ''}">${icon(v[2])}<span>${SHORT[v[0]] || v[1].split(' ')[0]}</span>${badges[v[0]] ? html`<span class="dot">${badges[v[0]]}</span>` : ''}</button>`)}<button data-do="more" class="${tabs.some(v => v[0] === route) ? '' : 'on'}">${icon('more')}<span>Más</span></button>`);
}
bind($('#side'), {
  fold: el => { const t = el.dataset.v; if (isOpen(t)) { shown.delete(t); if (peek === t) peek = ''; } else { shown.add(t); reveal(`[data-key="g${t}"]`); } keep(); drawShell(); },
  slim: () => { menu.slim = !slim(); keep(); drawShell(); },
});
// Las pantallas que se ajustan al ancho disponible (el plano) se redibujan al terminar la animación.
$('#side').addEventListener('transitionend', e => { const v = current?.view; if (e.target.id === 'side' && v?.ready && v.ticks) render($('#view'), v.render()); });
bind($('#tabs'), {
  go: el => go(el.dataset.id),
  more: () => sheet({title: 'Todas las secciones', body: html`${VIEWS.map(([t, , l]) => html`<div class="all">${t ? html`<h3>${t}</h3>` : ''}${l.filter(v => v[0] !== 'salon').map(v => html`<button class="nav" data-do="pick" data-id="${v[0]}">${icon(v[2])}${v[1]}${badge(v[0])}</button>`)}</div>`)}`, actions: s => ({pick: el => { s.close(); go(el.dataset.id); }})}),
});
bind($('#top'), {
  gear: () => go('ajustes'),
  user: () => sheet({title: me.name, sub: me.role_name, body: html`<button class="btn full" data-do="profile">${icon('id')}Mi perfil</button>${can('floor') ? html`<button class="btn full" data-do="shift">${icon('star')}Mi turno y mis opiniones</button>` : ''}<button class="btn full" data-do="swap">${icon('swap')}Cambiar de usuario con PIN</button>
      <form method="post" action="/salir/"><input type="hidden" name="csrfmiddlewaretoken" value="${document.cookie.match(/csrftoken=([^;]+)/)?.[1] || ''}"><button class="btn red full">${icon('out')}Cerrar sesión</button></form>`,
    actions: s => ({shift: async () => { s.close(); await (await import('./views/_cierre.js')).myShift(); }, profile: async () => { s.close(); go('perfil'); }, swap: () => { s.close(); pinPad('Cambiar de usuario', async d => { await post('switch', d); location.hash = ''; location.reload(); }); }})}),
});
export async function pinPad(title, done) {
  const {rows} = await get('people');
  let who = me.id, pin = '';
  const s = sheet({title, sub: 'Elige tu nombre e ingresa tu PIN.', body: () => html`<select class="in" data-change="who" aria-label="Persona">${opts(rows, who)}</select>
      <div class="big right" style="text-align:center;min-height:38px" aria-label="${pin.length} dígitos">${'•'.repeat(pin.length) || html`<span class="mute" style="font-size:15px;font-weight:600">PIN</span>`}</div>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:9px">${[1, 2, 3, 4, 5, 6, 7, 8, 9, '', 0, '←'].map(n => n === '' ? html`<span></span>` : html`<button class="btn lg" data-do="key" data-n="${n}" aria-label="${n === '←' ? 'Borrar' : n}">${n}</button>`)}</div>`,
    foot: () => html`<button class="btn pri lg" data-do="ok" ${pin.length < 4 ? html`disabled` : ''}>Confirmar</button>`,
    actions: s => ({who: el => { who = +el.value; }, key: el => { pin = el.dataset.n === '←' ? pin.slice(0, -1) : (pin + el.dataset.n).slice(0, 6); s.draw(); }, ok: async () => { try { await done({user: who, pin}); s.close(); } catch (e) { pin = ''; s.draw(); throw e; } }})});
}

/** Cada vista exporta {title, topics, load(), render(), actions}. Solo se descarga al abrirla. */
async function open() {
  const [, id, ...params] = (location.hash || '#/' + start()).split('/');
  const def = FLAT.find(v => v[0] === id);
  if (!def) return go(start());
  if (id === 'salon' && PHONE.matches) return location.replace('#/comandero');
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  current?.stop?.();
  current?.abort.abort();
  route = id;
  const root = $('#view'), abort = new AbortController(), me_ = current = {abort};
  $('#title').textContent = document.title = def[1];
  root.className = 'view';
  peek = VIEWS.find(g => g[2].includes(def))[0];
  document.body.classList.remove('mono');
  root.replaceChildren();
  drawShell();
  reveal('.menu .nav.on');
  try {
    const make = (await import(`./views/${id}.js`).catch(outdated)).default;
    if (current !== me_) return;
    const draw = () => { if (current === me_ && view.ready) { root.className = 'view ' + (view.layout?.() ?? view.layout_ ?? ''); render(root, view.render()); } };
    const view = make({draw, params, root, reload: async () => { await view.load(); view.ready = true; draw(); }});
    Object.assign(me_, {view, stop: view.stop});
    bind(root, view.actions || {}, abort.signal);
    render(root, html`<div class="page"><p class="mute" style="padding:30px;text-align:center">Cargando…</p></div>`);
    await view.load();
    view.ready = true;
    draw();
    root.scrollTop = 0;
    view.mounted?.();
  } catch (e) {
    if (current === me_) render(root, empty('alert', 'No se pudo abrir', e.message, html`<button class="btn" onclick="location.reload()">Reintentar</button>`));
  }
}
/** Si la app se actualizó con la pestaña abierta, sus archivos ya no existen: recarga una vez, solo si hay servidor. */
async function outdated(error) {
  const last = +sessionStorage.recarga || 0;
  if (Date.now() - last > 20000 && await fetch('/entrar/', {method: 'HEAD'}).then(r => r.ok, () => false)) { sessionStorage.recarga = Date.now(); location.reload(); await new Promise(() => {}); }
  throw error;
}
addEventListener('hashchange', open);
online.on = ok => { $('#net').hidden = ok; if (ok) refresh(['*']); };

async function refresh(topics) {
  const v = current?.view;
  if (topics.includes('config')) { try { Object.assign(config, await get('settings')); drawShell(); } catch { /* reintenta con el próximo cambio */ } }
  bus.dispatchEvent(new CustomEvent('topics', {detail: topics}));
  if (v?.ready && (topics[0] === '*' || v.topics?.some(t => topics.includes(t)))) { try { await v.load(); if (current?.view === v) { render($('#view'), v.render()); v.updated?.(); } } catch { /* reintenta en el próximo pulso */ } }
}
setInterval(() => { const v = current?.view; if (v?.ready && v.ticks && !document.hidden) render($('#view'), v.render()); }, 15000);

$('#avatar').textContent = me.name.split(' ').map(w => w[0]).slice(0, 2).join('').toUpperCase();
$('#who').textContent = me.name;
$('#role').textContent = me.role_name;
// Alto realmente visible: descuenta el teclado del teléfono.
const fit = () => document.documentElement.style.setProperty('--vvh', `${Math.round(visualViewport.height)}px`);
if (window.visualViewport) { fit(); visualViewport.addEventListener('resize', fit); }
tips();
open();
requestAnimationFrame(() => requestAnimationFrame(() => $('#app').classList.add('live-menu'))); // sin animar la primera carga
pulse(refresh);
if (can('floor', 'charge', 'cash', 'crm')) import('./views/_cierre.js').catch(() => {});
if (can('floor', 'charge', 'cash', 'price', 'finance')) import('./views/_solicitudes.js').catch(() => {});
export {readForm};
