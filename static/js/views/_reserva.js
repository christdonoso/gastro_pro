// Piezas de las reservas que comparten la agenda, el plano del salón y el comandero.
import {html, icon, plural, post, raw, sheet, toast} from '../core.js';

/** Canal por el que llegó la reserva: [nombre, ícono, tono]. */
export const SOURCES = {whatsapp: ['WhatsApp', 'chat', 'green'], instagram: ['Instagram', 'insta', 'violet'], phone: ['Teléfono', 'phone', 'blue'], local: ['En el local', 'home', ''], other: ['Otro', 'more', '']};
export const source = (k, short) => { const s = SOURCES[k]; return s ? html`<span class="pill ${s[2]}" title="${s[0]}">${icon(s[1])}${short ? '' : s[0]}</span>` : html`<span class="small mute">Sin canal</span>`; };
export const sourcePick = (value, action = 'source') => html`<div class="canales" role="group" aria-label="Canal de la reserva">${Object.entries(SOURCES).map(([k, [l, ic]]) => html`<button type="button" data-do="${action}" data-v="${k}" class="c-${k} ${k === value ? 'on' : ''}" aria-pressed="${String(k === value)}">${icon(ic)}${l}</button>`)}</div>`;
/** Personas que ya llegaron, con un toque por cada una. */
export const arrivals = b => html`<div class="llegan" role="group" aria-label="Personas que llegaron"><button data-do="arrive" data-id="${b.id}" data-n="-1" aria-label="Una menos" ${b.arrived ? '' : raw('disabled')}>${icon('minus')}</button><span><b class="num">${b.arrived}</b><small>de ${b.party}</small></span><button data-do="arrive" data-id="${b.id}" data-n="1" aria-label="Llegó una persona más">${icon('plus')}</button></div>`;

/** Abre la mesa de una reserva: pregunta cuántos llegaron y dónde se sientan. `free` son las mesas desocupadas. `other` agrega la salida «es otro grupo». */
export function seatSheet(b, free, done, other) {
  let count = b.arrived || b.party, all = false, table = free.some(t => t.id === b.table) ? b.table : (free.filter(t => t.seats >= b.party).sort((x, y) => x.seats - y.seats)[0] || {}).id;
  const list = () => { const fit = free.filter(t => t.seats >= b.party || t.id === table).sort((x, y) => (y.id === b.table) - (x.id === b.table) || x.seats - y.seats); return all || !fit.length ? free : fit.slice(0, 8); };
  return sheet({title: b.name, ic: 'cal', sub: `Reserva para ${plural(b.party, 'persona')}`,
    body: () => html`<div class="field"><span>¿Cuántas personas llegaron?</span><div class="llegan big"><button data-do="n" data-n="-1" aria-label="Una menos" ${count > 1 ? '' : raw('disabled')}>${icon('minus')}</button><span><b class="num">${count}</b><small>de ${b.party}</small></span><button data-do="n" data-n="1" aria-label="Una más">${icon('plus')}</button></div><small>Podrás sumar a quienes lleguen después.</small></div>
      <div class="field"><span>Mesa</span>${b.table && !free.some(t => t.id === b.table) ? html`<p class="note amber">${icon('alert')}<span>La mesa ${b.table_number} que tenía asignada sigue ocupada.</span></p>` : ''}${free.length ? html`<div class="opt">${list().map(t => html`<button data-do="t" data-id="${t.id}" class="${t.id === table ? 'on' : ''}" aria-pressed="${String(t.id === table)}">Mesa ${t.number} · ${t.seats} p</button>`)}${!all && list().length < free.length ? html`<button data-do="all">Ver todas</button>` : ''}</div>` : html`<p class="note amber">No hay mesas libres en este momento.</p>`}</div>`,
    foot: () => html`${other ? html`<button class="btn" data-do="other">Es otro grupo</button>` : html`<button class="btn" data-do="_close">Volver</button>`}<button class="btn go" data-do="ok" ${table ? '' : raw('disabled')}>${icon('table')}${table ? `Abrir mesa ${free.find(t => t.id === table).number}` : 'Elige una mesa'}</button>`,
    actions: x => ({n: el => { count = Math.max(1, Math.min(60, count + +el.dataset.n)); x.draw(); }, t: el => { table = +el.dataset.id; x.draw(); }, all: () => { all = true; x.draw(); }, other: () => { x.close(); other(); },
      ok: async () => { const t = free.find(v => v.id === table), o = await post(`bookings/${b.id}/seat`, {table, arrived: count}); x.close(); toast(`${b.name}: mesa ${t.number}${t.room ? `, ${t.room}` : ''}`); await done(o); }})});
}
