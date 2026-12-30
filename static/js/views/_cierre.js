// Cierre de mesa: qué se pagó y qué opinó el cliente, en una tarjeta que no interrumpe y se cierra sola.
import {bind, empty, get, html, icon, money, num, plural, post, render, sheet, time, toast} from '../core.js';
import {bus, can, me} from '../app.js';
import {play} from '../sound.js';
import {tray} from './_bandeja.js';

const SHARED = ['cocina', 'barra', 'entregas']; // pantallas a la vista de todos: ahí no se muestran opiniones
const shared = () => SHARED.includes(location.hash.split('/')[1]);
export const stars = n => html`<span class="stars" role="img" aria-label="${n} de 5">${'★'.repeat(n)}${'☆'.repeat(5 - n)}</span>`;
/** Notas de una opinión: la atención va aparte del servicio, que también depende de la comida y los tiempos. */
const marks = r => html`<div class="marks">${r.service ? html`<span>${r.waiter_id === me.id ? 'Tu atención' : `Atención${r.waiter ? ` de ${r.waiter}` : ''}`}${stars(r.service)}</span>` : ''}<span>El servicio${stars(r.rating)}</span></div>${r.comment ? html`<q>${r.comment}</q>` : html`<small class="mute">Sin comentario</small>`}`;

let box, cards = [], known = null;
const WAIT = 15; // segundos en pantalla si no hay opinión; con opinión, queda hasta que la cierren
function draw() {
  if (!box) { box = tray('cierres'); bind(box, actions); }
  render(box, html`${cards.map(c => c.alert ? alertCard(c) : payCard(c))}`);
}
function alertCard({key, alert: r}) {
  return html`<article class="cierre bad" data-key="${key}"><header><i>${icon('alert')}</i><div class="grow"><strong>${r.title}: mala experiencia</strong><small>${r.live ? 'Sigue en el local. Acércate antes de que se vaya.' : `Ya pagó${r.waiter ? ` · atendió ${r.waiter}` : ''}`}</small></div><button data-do="hide" data-k="${key}" aria-label="Cerrar aviso">${icon('x')}</button></header>
    <section class="opina">${marks(r)}</section><footer><button class="btn sm grow" data-do="solved" data-k="${key}" data-id="${r.id}">${icon('check')}Ya lo resolví</button></footer></article>`;
}
function payCard({key, title, pay, change, reviews}) {
  const free = pay?.table && can('floor');
  return html`<article class="cierre" data-key="${key}"><header><i>${icon(pay ? 'check' : 'star')}</i><div class="grow"><strong>${title}${pay ? ' pagada' : ''}</strong>${pay ? '' : html`<small>El cliente dejó su opinión</small>`}</div><button data-do="hide" data-k="${key}" aria-label="Cerrar aviso">${icon('x')}</button></header>
    ${pay ? html`<dl><div><dt>Total</dt><dd class="num">${money(pay.total)}</dd></div><div><dt>Propina</dt><dd class="num">${pay.tip ? money(pay.tip) : '—'}${pay.tip && pay.net ? html` <small>${num(pay.tip / pay.net * 100, 0)}%</small>` : ''}</dd></div>${change ? html`<div class="chg"><dt>Vuelto</dt><dd class="num">${money(change)}</dd></div>` : ''}</dl>` : ''}
    ${reviews.length ? reviews.map(r => html`<section class="opina" data-key="o${r.id}"><h4>Lo que opinó el cliente</h4>${marks(r)}</section>`) : html`<small class="mute">El cliente aún no deja su opinión.${pay?.waiter === me.id ? ' Si lo hace, aparecerá aquí.' : ''}</small>`}
    <footer>${reviews.length || !free ? html`<button class="btn grow" data-do="hide" data-k="${key}">Entendido</button>` : ''}${free ? html`<button class="btn go grow" data-do="free" data-k="${key}">${icon('broom')}Mesa limpia</button>` : ''}</footer></article>`;
}
const drop = key => { cards = cards.filter(c => c.key !== key); draw(); };
const actions = {
  hide: el => drop(el.dataset.k),
  free: async el => { const c = cards.find(x => x.key === el.dataset.k); await post(`tables/${c.pay.table}/clean`); drop(c.key); toast(`${c.title} disponible`); },
  solved: async el => { await post('crm/surveys', {id: +el.dataset.id}); drop(el.dataset.k); toast('Marcado como resuelto'); },
};
function put(key, patch) {
  const c = cards.find(x => x.key === key);
  if (c) { if (patch.reviews) patch.reviews = [...c.reviews, ...patch.reviews.filter(r => !c.reviews.some(x => x.id === r.id))]; Object.assign(c, patch); } else { cards.push({key, reviews: [], ...patch}); cards = cards.slice(-3); }
  const now = cards.find(x => x.key === key);
  now.left = now.reviews.length ? Infinity : WAIT;
}
// El tiempo solo corre cuando la tarjeta se puede leer: sin hojas abiertas, con la pestaña visible y sin el cursor encima.
setInterval(() => {
  if (!cards.length || document.hidden || document.querySelector('dialog[open]') || box.matches(':hover') || box.contains(document.activeElement)) return;
  const n = cards.length;
  for (const c of cards) if (!c.alert) c.left--;
  cards = cards.filter(c => c.alert || c.left > 0);
  if (cards.length !== n) draw();
}, 1000);

/** La llama quien cobra, apenas se completa la cuenta. */
export function tableClosed(pay, change = 0) {
  known?.add(`o${pay.order}`);
  for (const r of pay.reviews) known?.add(`r${r.id}`);
  put(`o${pay.order}`, {title: pay.title, pay, change, reviews: pay.reviews}); draw(); check();
}

/** Avisos personales. La primera carga solo toma nota de lo que ya había. */
let busy = false, again = false;
async function check() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    const s = await get('notices'), first = !known, fresh = k => { if (known.has(k) || shared() && !first) return false; known.add(k); return !first; }; // en un monitor compartido espera a que se cambie de pantalla
    known ||= new Set();
    let sound = '';
    for (const p of s.parts) if (fresh(`p${p.id}`)) { toast(`${p.title}: pagaron ${money(p.total)} · faltan ${money(p.due)}`, false, 8000); sound = 'dispatched'; }
    for (const c of s.closed) if (fresh(`o${c.order}`) && c.by !== me.id) { put(`o${c.order}`, {title: c.title, pay: c}); sound = 'dispatched'; }
    const alerts = new Set(s.alerts.map(r => `a${r.id}`));
    cards = cards.filter(c => !c.alert || alerts.has(c.key)); // otra persona ya lo resolvió
    for (const r of s.alerts) if (fresh(`a${r.id}`)) { put(`a${r.id}`, {alert: r, title: r.title}); sound = 'incoming'; }
    for (const r of s.reviews) if (fresh(`r${r.id}`)) { put(`o${r.order}`, {title: r.title, reviews: [r]}); sound ||= 'dispatched'; }
    if (sound) { play(sound); navigator.vibrate?.([80, 50, 80]); }
    if (cards.length || box) draw();
  } catch { /* reintenta con el próximo cambio */ } finally { busy = false; if (again) { again = false; check(); } }
}
if (can('floor', 'charge', 'cash', 'crm')) {
  check();
  bus.addEventListener('topics', e => { if (e.detail.some(t => ['*', 'sales', 'crm'].includes(t))) check(); });
  addEventListener('hashchange', () => { if (!shared()) check(); });
}

/** Resumen propio del turno, con todas las opiniones de sus mesas. */
export async function myShift() {
  const s = await get('shift/mine'), low = s.reviews.filter(r => r.low);
  const row = r => html`<article class="op ${r.low ? 'low' : ''}" data-key="r${r.id}"><div class="row between"><strong class="strong">${r.title}</strong><span class="small mute">${time(r.at)}</span></div>${marks(r)}</article>`;
  sheet({title: 'Mi turno', ic: 'star', sub: `Tus mesas desde las ${time(s.since)}.`, body: html`<dl class="triple"><div><dt>Mesas pagadas</dt><dd class="num">${s.visits}</dd></div><div><dt>Venta</dt><dd class="num">${money(s.net)}</dd></div><div><dt>Propina</dt><dd class="num">${money(s.tip)}</dd></div></dl>
      <div class="row between"><div><h3>Tu atención, últimos 30 días</h3><span class="small mute">${s.month.n ? `${plural(s.month.n, 'opinión', 'opiniones')}${s.month.n < 10 ? '. Aún son pocas para sacar conclusiones' : ''}` : 'Aún sin notas'}</span></div>${s.month.n ? html`<span class="big num" style="font-size:24px;white-space:nowrap">${num(s.month.avg)} <small class="mute" style="font-size:14px">de 5</small></span>` : ''}</div>
      ${s.reviews.length ? html`<h3>Opiniones de este turno</h3>${s.reviews.filter(r => !r.low).map(row)}${low.length ? html`<h3>Para mejorar</h3><p class="small mute">Una nota puede deberse a la comida, la espera o la atención. Fíjate en lo que cuenta el comentario y convérsalo con tu encargado.</p>${low.map(row)}` : ''}` : empty('star', 'Aún sin opiniones en este turno', 'Aparecen cuando la mesa ya pagó.')}`,
    foot: html`<button class="btn pri" data-do="_close">Listo</button>`});
}
