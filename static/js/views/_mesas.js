// Lógica de las mesas, común al plano del salón y al comandero del teléfono.
import {confirmSheet, empty, get, html, icon, mins, money, plural, post, setClock, sheet, time, toast} from '../core.js';
import {badges, can, config, drawShell, me} from '../app.js';
import {cartCount, loadMenu, openTableSheet, orderPanel} from './_orden.js';
import {play} from '../sound.js';
import {listStatus} from './_listas.js';

/** Un único estado por mesa, con la alerta más urgente primero. */
export function tableState(t, o, booking) {
  if (!o) return t.cleaning ? {c: 'clean', l: 'En limpieza', p: 3} : booking ? {c: 'booked', l: `${time(booking.at)} ${booking.name}`, p: 4} : {c: 'free', l: 'Libre', p: 9};
  const live = o.lines.filter(l => !l.held && (l.status === 'sent' || l.status === 'cooking')), worst = Math.max(0, ...live.map(l => mins(l.at) - Math.max(l.cook, config.wait_alert)));
  const ready = o.lines.filter(l => l.status === 'ready');
  if (o.call) return {c: o.status === 'bill' ? 'bill' : 'late', l: o.call.startsWith('Pedido') ? 'Pidió por QR' : 'Te llama', flag: 'bell', t: mins(o.call_at), p: 0, tone: o.status === 'bill' ? 'violet' : ''};
  if (ready.length) return {c: 'ready', l: `${ready.length} por entregar`, flag: 'check', t: mins(ready[0].ready_at), p: 1, tone: 'green'};
  if (worst > 0) return {c: 'late', l: 'Cocina atrasada', flag: 'clock', t: Math.max(...live.map(l => mins(l.at))), p: 1};
  if (o.status === 'bill') return {c: 'bill', l: 'Espera cuenta', p: 2};
  if (!o.lines.length) return {c: mins(o.opened_at) > config.no_order_alert ? 'late' : 'busy', l: 'Sin pedir', p: mins(o.opened_at) > config.no_order_alert ? 1 : 5, ...(mins(o.opened_at) > config.no_order_alert ? {flag: 'clock', t: mins(o.opened_at)} : {})};
  return {c: 'busy', l: live.length ? 'En cocina' : 'Servida', p: 6};
}

/** Estado del salón, mesa abierta y su comanda. `tickets` agrega las comandas de cocina y barra; `opened` y `closed` avisan al abrir y cerrar una mesa. */
export function floorDesk({draw, reload, root, tickets = false, opened = () => {}, closed = () => {}}) {
  let channel = '', seen = null;
  const d = {
    s: null, tickets: [], sel: null, panel: null,
    orderOf: id => d.s.orders.find(o => o.table === id),
    isOpen: reg => !!d.s.registers.find(r => r.id === reg)?.open,
    roomOpen: t => !d.s.shift.overdue && d.isOpen(d.s.rooms.find(r => r.id === t.room)?.register),
    regName: id => d.s.registers.length > 1 ? d.s.registers.find(r => r.id === id)?.name || '' : '',
    bookingOf: id => d.s.bookings.find(b => b.table === id),
    put(o) {
      if (!o) d.s.orders = d.s.orders.filter(x => x.table !== d.sel);
      else { const i = d.s.orders.findIndex(x => x.id === o.id); i < 0 ? d.s.orders.push(o) : d.s.orders[i] = o; if (o.table && o.table !== d.sel) return d.openTable(o.table); }
      draw();
    },
    close() { d.sel = d.panel = null; closed(); draw(); },
    async openTable(id) {
      const t = d.s.tables.find(x => x.id === id), ch = d.s.rooms.find(r => r.id === t.room)?.channel || 'salon';
      if (ch !== channel) { await loadMenu(ch); channel = ch; }
      d.sel = id;
      d.panel = orderPanel({key: `t${id}`, order: () => d.orderOf(id), table: () => d.s.tables.find(x => x.id === id), names: () => d.s.names, waiters: () => d.s.waiters, tables: () => d.s.tables.filter(x => !d.orderOf(x.id) && d.roomOpen(x)), closed: () => !d.isOpen(d.orderOf(id)?.register ?? d.s.rooms.find(r => r.id === d.s.tables.find(x => x.id === id).room)?.register), overdue: () => d.s.shift.overdue, draw, changed: o => { d.put(o); if (!o) { d.close(); reload(); } }, close: d.close});
      opened(); draw(); d.panel.focus(root);
    },
    /** Tocar una mesa: termina la limpieza, sienta la reserva, abre la mesa o muestra su comanda. */
    async tap(id) {
      const t = d.s.tables.find(x => x.id === id), b = d.bookingOf(id);
      if (t.cleaning && !d.orderOf(id)) { await post(`tables/${id}/clean`); t.cleaning = false; draw(); return toast(`Mesa ${t.number} disponible`); }
      if (b && !d.orderOf(id)) { const go = await confirmSheet(`Reserva de ${b.name}`, `${plural(b.party, 'persona')} a las ${time(b.at)}. ¿Ya llegaron?`, 'Sentar reserva', false); if (go) return d.put(await post(`bookings/${b.id}/seat`)); }
      if (d.orderOf(id) || cartCount('t' + id)) return d.openTable(id);
      if (!d.roomOpen(t)) return toast(d.s.shift.overdue ? 'Cierra la jornada anterior para usar la mesa' : 'Abre la caja de este salón para usar la mesa', true);
      if (!can('floor')) return toast(`Mesa ${t.number} está libre`);
      openTableSheet({...t, room_name: d.s.rooms.find(r => r.id === t.room)?.name}, d.s.waiters, me.id, async o => { d.sel = id; d.put(o); await d.openTable(id); });
    },
    async load() {
      const [state, kitchen] = await Promise.all([get('salon'), tickets ? get('kitchen') : null, channel ? loadMenu(channel) : loadMenu('salon').then(() => { channel = 'salon'; })]);
      d.s = state; d.tickets = kitchen?.tickets || []; setClock(state.now);
      // Avisos: un plato pasó a listo, o un cliente llama desde su mesa.
      const next = new Set([...d.tickets.flatMap(t => t.lines), ...state.orders.flatMap(o => o.lines)].filter(l => l.status === 'ready').map(l => 'l' + l.id).concat(state.orders.filter(o => o.call).map(o => `c${o.id}${o.call_at}`)));
      if (seen) { const fresh = [...next].filter(k => !seen.has(k)); if (fresh.length) { play(fresh.some(k => k[0] === 'l') ? 'ready' : 'incoming'); navigator.vibrate?.([120, 60, 120]); } }
      seen = next;
      badges.salon = badges.comandero = state.tables.filter(t => { const o = d.orderOf(t.id); return o && tableState(t, o).p <= 1; }).length; drawShell();
    },
  };
  return d;
}

/** Salón cerrado: sin listas de apertura ni caja abierta no se comanda. Las cuentas pendientes se pueden revisar. */
export function closedRoom(pending, shift, extra = '', name = '') {
  const late = shift.overdue, moment = late ? 'close' : 'open', lists = shift.lists.filter(l => l.moment === moment), left = lists.filter(l => !l.done).length;
  const title = late ? 'Falta cerrar la jornada anterior' : name ? `${name} está cerrada` : 'El salón está cerrado';
  const text = late ? `La caja quedó abierta desde otro día. ${pending.length ? 'Cobra lo pendiente' : left ? 'Completa las listas de cierre' : 'Todo está listo'}${left && pending.length ? ', completa las listas' : ''} y cierra la caja para comenzar hoy.`
    : left ? `${left === 1 ? 'Falta una lista' : `Faltan ${left} listas`} de apertura para poder abrir la caja y comandar.` : can('cash') ? 'El local está listo. Abre la caja para poder abrir mesas, comandar y cobrar.' : 'Podrás comandar cuando la persona a cargo abra la caja. Esta pantalla se actualiza sola.';
  return html`<div class="closed"><div>${empty('lock', title, text, html`<div class="row wrap" style="justify-content:center">${can('cash') && (late || !left) ? html`<a class="btn pri lg" href="#/caja">${icon('cash')}${late ? 'Ir a cerrar la caja' : 'Ir a abrir la caja'}</a>` : ''}${extra}</div>`)}
    ${lists.length ? html`<section class="card"><header><h2>Listas de ${late ? 'cierre' : 'apertura'}</h2><span class="pill ${left ? 'amber' : 'green'}">${lists.length - left} de ${lists.length}</span></header>${listStatus(shift.lists, moment)}</section>` : ''}
    ${pending.length ? html`<section class="card"><header><div><h2>Cuentas que quedaron abiertas</h2><span class="small mute">${late ? 'Cóbralas para poder cerrar la caja.' : 'Se cobran cuando se abra la caja.'}</span></div></header><div class="list">${pending.map(o => html`<div><span class="grow"><strong class="strong">${o.title}</strong>${o.table && o.label ? ` · ${o.label}` : ''}</span><strong class="num strong">${money(o.due)}</strong><button class="btn sm" data-do="open" data-id="${o.table || o.id}">Ver</button></div>`)}</div></section>` : ''}</div></div>`;
}

/** Código QR para abrir el comandero en un teléfono de la misma red. */
export async function phoneAccess() {
  const r = await get('comandero/qr');
  sheet({title: 'Comandero en el teléfono', ic: 'phone', sub: 'Escanéalo con la cámara. Cada persona entra con su usuario.', body: html`${r.open ? '' : html`<div class="note amber" style="display:grid;gap:6px"><strong>Los teléfonos aún no pueden entrar</strong><span>El sistema está atendiendo solo a este equipo. Conéctalo al wifi del local, detenlo y ábrelo así:</span><code style="user-select:all;overflow-wrap:anywhere">env/bin/python manage.py runserver 0.0.0.0:${r.port}</code></div>`}
      <div class="qr" data-keep></div><p class="strong" style="text-align:center;user-select:all;overflow-wrap:anywhere">${r.url}</p>
      <p class="small mute" style="text-align:center">El teléfono debe estar en el mismo wifi. Para dejarlo como una app: menú del navegador → «Agregar a pantalla de inicio».</p>`,
    foot: html`<button class="btn pri" data-do="_close">Listo</button>`}).el.querySelector('.qr').innerHTML = r.svg;
}
