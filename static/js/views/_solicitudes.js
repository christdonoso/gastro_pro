// Solicitudes de cortesía o descuento: avisan a quien puede autorizar, y a quien las pidió cuando hay respuesta.
import {bind, formSheet, get, html, icon, money, post, render, since, toast} from '../core.js';
import {badges, bus, can, drawShell} from '../app.js';
import {play} from '../sound.js';
import {tray} from './_bandeja.js';
import {howMuch, priceAfter, priceSheet, whatFor} from './_rebaja.js';

const SHARED = ['cocina', 'barra', 'entregas'], shared = () => SHARED.includes(location.hash.split('/')[1]);
const VERB = {free: 'una cortesía', pct: 'un descuento', price: 'un precio especial'};
let data = {pending: [], mine: []}, known = null, hidden = new Set(), box;

const worth = r => r.items.length ? r.items.reduce((t, i) => t + (i.price - priceAfter(r.kind, r.value, i.price)) * i.qty, 0) : r.due - priceAfter(r.kind, r.value, r.due);
const detail = r => html`<div class="pide">${r.items.length ? r.items.map(i => html`<div><span class="grow">${i.qty} × ${i.name}</span><s class="num mute">${money(i.price * i.qty)}</s><b class="num">${money(priceAfter(r.kind, r.value, i.price) * i.qty)}</b></div>`) : html`<div><span class="grow">Toda la cuenta</span><b>${howMuch(r)}</b></div>`}<q>${r.reason}</q></div>`;

/** Decisión de quien autoriza. También se abre desde la cuenta. */
export const decide = {
  approve: async r => { await post(`prices/${r.id}/approve`); toast('Aplicado a la cuenta'); },
  change: r => priceSheet({title: 'Modificar antes de aplicar', sub: `${r.title} · lo pidió ${r.by}`, lines: r.items.map(i => ({line: i.line, name: i.name, max: i.qty, price: i.price})), whole: !r.items.length, due: r.due ?? 0, start: {kind: r.kind, value: r.value || '', items: r.items, reason: r.reason}, label: 'Aplicar', send: async d => { await post(`prices/${r.id}/approve`, d); toast('Aplicado a la cuenta'); }}),
  grant: async r => { await post(`prices/${r.id}/grant`); toast(`${r.by} puede editar el precio una vez, durante 15 minutos`, false, 4000); },
  reject: r => formSheet({title: 'Rechazar solicitud', ic: 'x', sub: `${whatFor(r)} · ${r.title}`, fields: [{name: 'reply', label: `Mensaje para ${r.by} (opcional)`, max: 140, place: 'Ej. Ofrécele un postre'}], label: 'Rechazar', save: async d => { await post(`prices/${r.id}/reject`, d); }}),
};
const askCard = r => html`<article class="cierre ask" data-key="s${r.id}"><header><i>${icon('tag')}</i><div class="grow"><strong>${r.title}</strong><small>${r.by} pide ${VERB[r.kind]} · ${since(r.at)}</small></div><button data-do="hide" data-id="${r.id}" aria-label="Ver después">${icon('x')}</button></header>
  ${detail(r)}${r.gone ? html`<p class="note amber">${icon('alert')}<span>La cuenta cambió desde que se pidió. Modifícala o recházala.</span></p>` : ''}
  <footer class="wrap"><button class="btn go full" data-do="approve" data-id="${r.id}" ${r.gone ? html`disabled` : ''}>${icon('check')}Aprobar${worth(r) > 0 ? ` · −${money(worth(r))}` : ''}</button><button class="btn sm grow" data-do="change" data-id="${r.id}">Modificar</button><button class="btn sm grow" data-do="grant" data-id="${r.id}">Dar permiso</button><button class="btn sm grow" data-do="reject" data-id="${r.id}">Rechazar</button></footer></article>`;
const RESULT = {applied: ['check', 'Aprobado', ''], rejected: ['x', 'No se aprobó', 'bad'], granted: ['edit', 'Puedes editar el precio', 'ask']};
const resultCard = r => { const [ic, title, cls] = RESULT[r.status]; return html`<article class="cierre ${cls}" data-key="m${r.id}"><header><i>${icon(ic)}</i><div class="grow"><strong>${title}</strong><small>${r.title} · ${r.decided_name}</small></div><button data-do="hide" data-id="${r.id}" aria-label="Cerrar aviso">${icon('x')}</button></header>
  <div class="pide"><div><span class="grow">${whatFor(r)}</span><b>${howMuch(r)}</b></div>${r.reply ? html`<q>${r.reply}</q>` : ''}</div>${r.status === 'granted' ? html`<footer><button class="btn pri grow" data-do="use" data-id="${r.id}">${icon('edit')}Editar precio</button></footer>` : html`<footer><button class="btn grow" data-do="hide" data-id="${r.id}">Entendido</button></footer>`}</article>`; };

/** Abre la hoja sobre una cuenta. `start` trae lo ya elegido y `grant`, el permiso que se va a usar. */
export function orderPrice(o, done, start = {}, grant = null) {
  const only = grant?.items.length ? Object.fromEntries(grant.items.map(i => [i.line, i.qty])) : null;
  const lines = o.lines.filter(l => l.left === l.qty && (!only || only[l.id])).map(l => ({line: l.id, name: l.name, max: Math.min(l.qty, only?.[l.id] ?? l.qty), price: l.base ?? l.price}));
  priceSheet({title: 'Cortesía o descuento', sub: o.title, lines, whole: !only, due: o.due, start, label: can('price') || grant ? 'Aplicar' : 'Enviar solicitud',
    note: can('price') ? '' : grant ? `${grant.decided_name} te dio permiso para un cambio. Al aplicarlo, el permiso termina.` : 'El precio cambia cuando alguien con permiso lo aprueba. Te avisaremos aquí mismo.',
    send: async d => { const r = await post(`orders/${o.id}/price`, {...d, ...(grant ? {grant: grant.id} : {})}); toast(r.applied ? 'Aplicado a la cuenta' : 'Solicitud enviada'); done?.(r.order); }});
}

/** Usa el permiso recibido, partiendo de lo que se había pedido. */
export const useGrant = (o, r, done) => orderPrice(o, x => { hidden.add(r.id); draw(); done?.(x); }, {kind: r.kind, value: r.value || '', items: r.items, reason: r.reason}, r);

function draw() {
  if (!box) { box = tray('solicitudes'); bind(box, actions); }
  const list = shared() ? [] : [...data.mine.filter(r => !hidden.has(r.id)).map(resultCard), ...data.pending.filter(r => !hidden.has(r.id)).slice(0, 3).reverse().map(askCard)];
  render(box, html`${list}`);
}
const find = el => [...data.pending, ...data.mine].find(r => r.id === +el.dataset.id);
const run = name => async el => { await decide[name](find(el)); if (name === 'approve' || name === 'grant') check(); };
const actions = {
  hide: el => { hidden.add(+el.dataset.id); draw(); }, approve: run('approve'), change: run('change'), grant: run('grant'), reject: run('reject'),
  use: async el => { const r = find(el), o = (await get('salon')).orders.find(x => x.id === r.order); if (!o) { hidden.add(r.id); draw(); return toast('Esa cuenta ya se cerró.', true); } useGrant(o, r); },
};
let busy = false, again = false;
async function check() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    data = await get('prices');
    const first = !known, now = [...data.pending.map(r => `s${r.id}`), ...data.mine.map(r => `m${r.id}${r.status}`)];
    if (first) data.mine.forEach(r => { if (r.status !== 'granted') hidden.add(r.id); }); // lo ya respondido no se repite al recargar
    const fresh = first ? [] : now.filter(k => !known.has(k)); known = new Set([...known || [], ...now]);
    if (fresh.length && !shared()) { play(fresh.some(k => k[0] === 's') ? 'incoming' : 'dispatched'); navigator.vibrate?.([80, 50, 80]); }
    if (badges.ventas !== (data.pending.length || undefined)) { data.pending.length ? badges.ventas = data.pending.length : delete badges.ventas; drawShell(); }
    if (data.pending.length || data.mine.length || box) draw();
  } catch { /* reintenta con el próximo cambio */ } finally { busy = false; if (again) { again = false; check(); } }
}
if (can('floor', 'charge', 'cash', 'price', 'finance')) {
  check();
  bus.addEventListener('topics', e => { if (e.detail.some(t => ['*', 'prices'].includes(t))) check(); });
  addEventListener('hashchange', () => { if (box) draw(); });
}
