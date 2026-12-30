// Comandero: buscador por nombre, cuentas, productos con su estado y totales a la vista. Lo «por comandar» vive en el equipo; solo «Enviar» usa la red.
import {asksOf, confirmSheet, empty, formSheet, get, html, icon, money, norm, opts, plural, post, sheet, since, time, toast, uid} from '../core.js';
import {can, config, me} from '../app.js';
import {checkout} from './_cobro.js';
import {returnSheet} from './_devolver.js';
import {howMuch, whatFor} from './_rebaja.js';
import {decide, orderPrice, useGrant} from './_solicitudes.js';

let menu = null;
export async function loadMenu(channel = 'salon') {
  const m = await get('menu', {channel});
  m.byId = Object.fromEntries(m.products.map(p => [p.id, p]));
  m.group = Object.fromEntries(m.groups.map(g => [g.id, g]));
  m.cat = Object.fromEntries(m.categories.map(c => [c.id, c]));
  m.area = Object.fromEntries(m.stations.map(s => [s.id, s.area]));
  return menu = m;
}
const read = key => { try { return JSON.parse(localStorage.getItem(key)) || {items: []}; } catch { return {items: []}; } };
export const cartCount = key => read('cart:' + key).items.reduce((n, i) => n + i.qty, 0);
const AREA = {cocina: 'cocina', barra: 'barra'};
export const lineState = l => l.later ? ['Para después', 'violet', 'pause'] : l.held ? ['Retenido', 'violet', 'pause'] : l.status === 'sent' ? [`En espera en ${AREA[l.area]}`, 'amber', 'clock'] : l.status === 'cooking' ? [`En ${AREA[l.area]}`, 'blue', 'fire'] : l.status === 'ready' ? ['Listo para servir', 'green', 'bell'] : ['Entregado', '', 'check'];
const phone = matchMedia('(max-width:860px)');
const REASONS = ['Error al pedir', 'Cliente se arrepintió', 'Cambio de mesa', 'Demora', 'Problema de calidad'];

/** ctx: {key, order(), table(), draw(), changed(orden), close(), create, names(), waiters(), tables()} */
export function orderPanel(ctx) {
  const key = 'cart:' + ctx.key;
  let cart = read(key), q = '', at = 0, acc = 0, hold = false;
  const save = () => { cart.items.length ? localStorage.setItem(key, JSON.stringify(cart)) : localStorage.removeItem(key); };
  const options = () => menu.groups.flatMap(g => g.options);
  const extras = mods => mods.reduce((s, id) => s + (options().find(o => o.id === id)?.price || 0), 0);
  const unit = i => (menu.byId[i.product]?.final || 0) + (i.parts || [i]).reduce((s, x) => s + extras(x.mods), 0);
  /** Cuánto de una línea va a la cuenta `n`. El precio de un combo se reparte entre sus unidades igual que en el servidor. */
  const share = (i, n) => {
    if (!i.parts) return i.seat === n ? unit(i) * i.qty : 0;
    const total = menu.byId[i.product]?.final || 0, w = i.parts.map(p => menu.byId[p.product]?.price || 0), base = w.reduce((a, b) => a + b, 0) || w.length; let run = 0, given = 0, out = 0;
    i.parts.forEach((p, k) => { run += base === w.length && !w[k] ? 1 : w[k]; const part = Math.floor(total * run / base) - given; given += part; if (p.seat === n) out += part + extras(p.mods); });
    return out * i.qty;
  };
  const inAcc = (i, n) => i.parts ? i.parts.some(p => p.seat === n) : i.seat === n;
  const sum = list => list.reduce((s, i) => s + unit(i) * i.qty, 0), units = list => list.reduce((s, i) => s + i.qty, 0);
  const accounts = () => ctx.order()?.accounts || [];
  const accName = n => accounts().find(a => a.n === n)?.name || (n ? `Cuenta ${n}` : 'General');
  const shown = list => acc ? list.filter(x => x.seat === acc) : list;
  const touch = () => { cart.key = null; save(); ctx.draw(); };
  const act = (name, data) => async () => { const o = await post(`orders/${ctx.order().id}/${name}`, data); ctx.changed(o.released ? null : o); return o; };
  const tip = v => Math.floor((2 * v * config.tip_rate + 100) / 200);

  function add(p, pick) {
    if (p.combo) return comboUnits({product: p.id, qty: 1, mods: [], note: '', seat: acc, parts: p.combo.flatMap(c => Array.from({length: c.qty}, () => ({product: c.product, mods: [], note: '', seat: acc, later: false})))}, true);
    if (p.groups.some(g => menu.group[g]?.min)) return customize({product: p.id, qty: 1, mods: pick ? [pick] : [], note: '', seat: acc}, true);
    const plain = cart.items.find(i => i.product === p.id && !i.mods.length && !i.note && i.seat === acc);
    plain ? plain.qty = Math.min(99, plain.qty + 1) : cart.items.push({product: p.id, qty: 1, mods: [], note: '', seat: acc});
    navigator.vibrate?.(8);
    touch();
  }
  /** Cada unidad de un combo por separado: su respuesta, su nota, su cuenta y si se manda ahora o después. */
  function comboUnits(item, isNew) {
    const p = menu.byId[item.product], draft = structuredClone(item), groups = u => asksOf(p.combo.find(c => c.product === u.product), menu.groups);
    const seen = {}, names = draft.parts.map(u => { const n = seen[u.product] = (seen[u.product] || 0) + 1, many = draft.parts.filter(x => x.product === u.product).length > 1; return `${menu.byId[u.product]?.name || 'Producto'}${many ? ` ${n}` : ''}`; });
    const missing = () => draft.parts.some(u => groups(u).some(g => g.options.filter(o => u.mods.includes(o.id)).length < g.min));
    sheet({title: p.name, ic: 'gift', sub: 'Cada unidad se comanda por separado.',
      body: () => html`<div class="units">${draft.parts.map((u, n) => html`<section data-key="u${n}"><div class="row between"><strong class="strong">${names[n]}</strong><div class="seg"><button type="button" data-do="when" data-i="${n}" data-v="" class="${u.later ? '' : 'on'}">Ahora</button><button type="button" data-do="when" data-i="${n}" data-v="1" class="${u.later ? 'on' : ''}">Después</button></div></div>
          ${groups(u).map(g => html`<div><span class="small mute">${g.name}${g.min ? html` <b class="warn">· hay que elegir</b>` : ''}</span><div class="opt" style="margin-top:6px">${g.options.map(o => html`<button type="button" data-do="mod" data-i="${n}" data-g="${g.id}" data-id="${o.id}" class="${u.mods.includes(o.id) ? 'on' : ''}" aria-pressed="${String(u.mods.includes(o.id))}" ${o.out && !u.mods.includes(o.id) ? html`disabled` : ''}>${o.name}${o.out ? html` <small>Agotado</small>` : o.price ? ` +${money(o.price)}` : ''}</button>`)}</div></div>`)}
          <div class="row"><input class="in grow" data-input="note" data-i="${n}" value="${u.note}" maxlength="140" placeholder="Nota: sin azúcar, con poco hielo…" aria-label="Nota de ${names[n]}">${accounts().length ? html`<select class="in" style="width:auto;max-width:45%" data-change="seat" data-i="${n}" aria-label="Cuenta de ${names[n]}">${opts([[0, 'General'], ...accounts().map(a => [a.n, a.name])], u.seat)}</select>` : ''}</div></section>`)}</div>
        ${draft.parts.some(u => u.later) ? html`<p class="note">${icon('pause')}<span>Lo que dejes para después queda en la cuenta y lo envías con un toque cuando el cliente lo pida.</span></p>` : ''}`,
      foot: () => html`${isNew ? html`<button class="btn" data-do="_close">Cancelar</button>` : html`<button class="btn red" data-do="del">${icon('trash')}Quitar</button>`}<button class="btn pri" data-do="ok" ${missing() ? html`disabled` : ''}>${isNew ? 'Agregar' : 'Guardar'} · ${money(unit(draft) * draft.qty)}</button>`,
      actions: s => ({when: el => { draft.parts[el.dataset.i].later = !!el.dataset.v; s.draw(); }, note: el => { draft.parts[el.dataset.i].note = el.value; }, seat: el => { draft.parts[el.dataset.i].seat = +el.value; },
        mod: el => { const u = draft.parts[el.dataset.i], g = menu.group[el.dataset.g], id = +el.dataset.id, on = u.mods.filter(m => g.options.some(o => o.id === m)); if (on.includes(id)) u.mods = u.mods.filter(m => m !== id); else { if (on.length >= g.max) u.mods = u.mods.filter(m => m !== on[0]); u.mods.push(id); } s.draw(); },
        del: () => { cart.items.splice(cart.items.indexOf(item), 1); s.close(); touch(); }, ok: () => { isNew ? cart.items.push(draft) : Object.assign(item, draft); s.close(); touch(); }})});
  }
  function customize(item, isNew) {
    if (item.parts) return comboUnits(item, isNew);
    const p = menu.byId[item.product], draft = structuredClone(item), groups = asksOf(p, menu.groups);
    sheet({title: p.name, ic: menu.cat[p.category]?.icon, sub: p.allergens ? `Contiene: ${p.allergens}` : p.description,
      body: () => html`${groups.map(g => html`<div><h3 style="margin-bottom:8px">${g.name} ${g.min ? html`<span class="pill amber">Elige ${g.min}</span>` : html`<span class="small mute">Opcional</span>`}</h3><div class="opt">${g.options.map(o => html`<button data-do="mod" data-g="${g.id}" data-id="${o.id}" class="${draft.mods.includes(o.id) ? 'on' : ''}" aria-pressed="${draft.mods.includes(o.id)}" ${o.out && !draft.mods.includes(o.id) ? html`disabled` : ''}>${o.name}${o.out ? html` <small>Agotado</small>` : o.price ? ` +${money(o.price)}` : ''}</button>`)}</div></div>`)}
        ${accounts().length ? html`<div><h3 style="margin-bottom:8px">Cargar a</h3><div class="opt">${[{n: 0, name: 'General'}, ...accounts()].map(a => html`<button data-do="seat" data-n="${a.n}" class="${draft.seat === a.n ? 'on' : ''}">${a.name}</button>`)}</div></div>` : ''}
        <label class="field"><span>Nota para ${AREA[menu.area[p.station]] || 'cocina'}</span><input class="in" data-input="note" value="${draft.note}" maxlength="140" placeholder="Ej. alergia, sin aliño, para compartir"></label>
        <div class="row between"><strong class="strong">Cantidad</strong><div class="step"><button data-do="qty" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${draft.qty}</b><button data-do="qty" data-n="1" aria-label="Más">${icon('plus')}</button></div></div>`,
      foot: () => html`${isNew ? html`<button class="btn" data-do="_close">Cancelar</button>` : html`<button class="btn red" data-do="del">${icon('trash')}Quitar</button>`}<button class="btn pri" data-do="ok" ${groups.some(g => g.options.filter(o => draft.mods.includes(o.id)).length < g.min) ? html`disabled` : ''}>${isNew ? 'Agregar' : 'Guardar'} · ${money(unit(draft) * draft.qty)}</button>`,
      actions: s => ({
        mod: el => { const g = menu.group[el.dataset.g], id = +el.dataset.id, ids = g.options.map(o => o.id), on = draft.mods.filter(m => ids.includes(m)); if (on.includes(id)) draft.mods = draft.mods.filter(m => m !== id); else { if (on.length >= g.max) draft.mods = draft.mods.filter(m => m !== on[0]); draft.mods.push(id); } s.draw(); },
        seat: el => { draft.seat = +el.dataset.n; s.draw(); }, note: el => { draft.note = el.value; }, qty: el => { draft.qty = Math.min(99, Math.max(1, draft.qty + +el.dataset.n)); s.draw(); },
        del: () => { cart.items.splice(cart.items.indexOf(item), 1); s.close(); touch(); }, ok: () => { isNew ? cart.items.push(draft) : Object.assign(item, draft); s.close(); touch(); },
      })});
  }
  async function submit() {
    if (cart.items.some(i => !menu.byId[i.product])) throw new Error('Quita los productos que ya no están en la carta.');
    cart.key ||= uid(); save(); // la misma clave se reutiliza si la red falla: nunca se duplica
    const order = ctx.order(), base = order ? {order: order.id} : ctx.table() ? {table: ctx.table().id, guests: 1} : await ctx.create();
    if (!base) return;
    const sent = cart.items.length, areas = new Set(cart.items.flatMap(i => i.parts ? i.parts.filter(u => !u.later).map(u => u.product) : [i.product]).map(id => menu.area[menu.byId[id]?.station]).filter(Boolean));
    const out = await post('orders/send', {...base, items: cart.items, key: cart.key, hold});
    cart = {items: []}; save(); hold = false; q = '';
    toast(areas.size ? `Comanda enviada a ${[...areas].map(a => AREA[a]).join(' y ')}` : 'Agregado a la cuenta para después');
    ctx.changed(out); return sent;
  }
  function lineSheet(l) {
    let qty = l.qty;
    if (l.status === 'served') return servedSheet(l);
    const [label, tone, ic] = lineState(l), boss = can('void', 'kitchen'), set = l.group ? ctx.order().lines.filter(x => x.group === l.group) : [], fresh = x => x.status === 'sent' && !x.remake && x.left === x.qty;
    const together = set.length > 1 && set.every(fresh), locked = !boss && (l.group ? !set.every(fresh) : !fresh(l) && (l.status !== 'sent' || l.remake)); let whole = l.group && (together || !boss), note = l.note;
    const free = l.left === l.qty && !l.promo;
    sheet({title: `${l.qty} × ${l.name}`, ic, tag: html`<span class="pill ${tone}">${label}</span>`, sub: `${l.combo ? `Del combo ${l.combo} · ` : ''}${l.held ? 'aún no se envía' : `enviado a las ${time(l.at)}`} · ${l.station}`, body: () => html`${l.later ? html`<label class="field"><span>Nota para ${AREA[l.area]}</span><input class="in" data-input="note" maxlength="140" value="${note}" placeholder="Ej. sin azúcar"></label><button class="btn go full" data-do="fire">${icon('send')}Enviar ahora a ${AREA[l.area]}</button>` : ''}${l.later ? '' : l.mods.length || l.note ? html`<p>${[...l.mods, l.note].filter(Boolean).join(' · ')}</p>` : ''}
      ${free ? html`<button class="btn full" data-do="price">${icon('tag')}Cortesía o descuento</button>` : ''}
      ${accounts().length && l.left > 0 ? html`<div><h3 style="margin-bottom:8px">Cargar a</h3><div class="opt">${[{n: 0, name: 'General'}, ...accounts()].map(a => html`<button data-do="seat" data-n="${a.n}" class="${l.seat === a.n ? 'on' : ''}">${a.name}</button>`)}</div></div>` : ''}
      ${locked ? html`<p class="note amber">${icon('lock')}${l.remake ? 'Es una devolución en curso.' : l.group ? 'Parte del combo ya está en preparación o pagada.' : 'Ya está en preparación.'} Un supervisor o quien cocina puede anularlo.</p>` : html`<div><h3 style="margin-bottom:8px">Anular${whole ? ` el combo completo: ${l.combo}` : ''}</h3>${together && boss ? html`<div class="seg" style="margin-bottom:10px"><button type="button" data-do="whole" data-v="1" class="${whole ? 'on' : ''}">Todo el combo</button><button type="button" data-do="whole" data-v="" class="${whole ? '' : 'on'}">Solo este</button></div>` : ''}${l.qty > 1 && l.status !== 'ready' ? html`<div class="row between" style="margin-bottom:10px"><span>Unidades</span><div class="step"><button data-do="q" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${qty}</b><button data-do="q" data-n="1" aria-label="Más">${icon('plus')}</button></div></div>` : ''}
        <div class="opt">${REASONS.map(r => html`<button data-do="void" data-r="${r}">${r}</button>`)}</div></div>`}`,
      actions: s => ({q: el => { qty = Math.max(1, Math.min(l.qty, qty + +el.dataset.n)); s.draw(); }, void: async el => { ctx.changed(await post(`lines/${l.id}/void`, {qty, reason: el.dataset.r, whole: !!whole})); s.close(); toast(whole ? 'Combo anulado: no se cobrará' : 'Producto anulado: no se cobrará'); }, whole: el => { whole = !!el.dataset.v; s.draw(); }, note: el => { note = el.value; }, fire: async () => { ctx.changed(await post(`lines/${l.id}/fire`, {note})); s.close(); toast(`Enviado a ${AREA[l.area]}`); }, price: () => { s.close(); rebate(l); }, seat: async el => { await act('assign', {lines: [l.id], seat: +el.dataset.n})(); s.close(); }})});
  }
  /** Lo ya entregado no se anula: se devuelve, y se elige entre reponerlo o dejar de cobrarlo. */
  function servedSheet(l) {
    const paid = l.left <= 0, s = returnSheet({id: l.id, name: l.name, units: paid ? l.qty : Math.max(1, Math.floor(l.left)), served: true, area: l.area}, {paid, sub: `Enviado a las ${time(l.at)} · ${l.station}`,
      top: html`${!paid && l.left === l.qty && !l.promo ? html`<button class="btn full" data-do="price">${icon('tag')}Cortesía o descuento</button>` : ''}${l.mods.length || l.note ? html`<p>${[...l.mods, l.note].filter(Boolean).join(' · ')}</p>` : ''}${accounts().length && l.left === l.qty ? html`<div><h3 style="margin-bottom:8px">Cargar a</h3><div class="opt">${[{n: 0, name: 'General'}, ...accounts()].map(a => html`<button data-do="seat" data-n="${a.n}" class="${l.seat === a.n ? 'on' : ''}">${a.name}</button>`)}</div></div>` : ''}`,
      actions: {seat: async el => { await act('assign', {lines: [l.id], seat: +el.dataset.n})(); s.close(); }, price: () => { s.close(); rebate(l); }}, done: r => ctx.changed(r.order)});
  }
  function accountForm(a) {
    const o = ctx.order(), n = a?.n || Math.max(0, ...accounts().map(x => x.n)) + 1;
    formSheet({title: a ? 'Editar cuenta' : 'Nueva cuenta', ic: 'split', sub: a ? '' : 'Lo que agregues mientras esté seleccionada se carga a esta cuenta y se cobra por separado.', values: a || {name: `Persona ${n}`, pax: 1},
      fields: [{name: 'name', label: 'Nombre', required: true, max: 40, place: 'Ej. Camila, Empresa, Mesa niños'}, {name: 'pax', label: 'Personas', type: 'number', half: true}],
      extra: !a && !accounts().length && o.guests > 1 && o.guests <= 20 ? html`<button class="btn full" data-do="each">${icon('users')}Crear una por persona (${o.guests})</button>` : '',
      actions: s => ({each: async () => { await act('edit', {accounts: Array.from({length: o.guests}, (_, i) => ({n: i + 1, name: `Persona ${i + 1}`, pax: 1}))})(); acc = 1; s.close(); ctx.draw(); }}),
      save: async d => { const row = {n, name: d.name.trim(), pax: +d.pax || 1}; await act('edit', {accounts: a ? accounts().map(x => x.n === n ? row : x) : [...accounts(), row]})(); acc = n; ctx.draw(); },
      remove: a && (async () => { await act('edit', {accounts: accounts().filter(x => x.n !== n)})(); cart.items.forEach(i => [i, ...(i.parts || [])].forEach(x => { if (x.seat === n) x.seat = 0; })); acc = 0; touch(); })});
  }
  /** Precuenta de la cuenta elegida. Si la mesa está dividida y no hay una seleccionada, pregunta cuál. */
  function pickBill(show) {
    const o = ctx.order(), total = n => o.lines.filter(l => n == null || l.seat === n).reduce((t, l) => t + l.due, 0);
    if (acc) return show(acc);
    if (!accounts().length) return show(null);
    const rows = [...accounts().map(a => [a.n, a.name]), [0, 'Sin asignar']].filter(([n]) => o.lines.some(l => l.seat === n));
    const s = sheet({title: '¿Qué precuenta?', ic: 'split', sub: `${o.title} tiene la cuenta dividida.`, body: html`${rows.map(([n, name]) => html`<button class="btn full" style="justify-content:space-between" data-do="one" data-n="${n}"><span>${name}</span><span class="num">${total(n) ? money(total(n)) : 'Pagada'}</span></button>`)}<button class="btn tint full" style="justify-content:space-between" data-do="one" data-n=""><span>Toda la mesa</span><span class="num">${money(total())}</span></button>`,
      actions: {one: el => { s.close(); return show(el.dataset.n === '' ? null : +el.dataset.n); }}});
  }
  const num1 = n => (+n).toLocaleString('es-CL');
  function customer() {
    const o = ctx.order();
    formSheet({title: acc ? `Cliente de la cuenta ${accName(acc)}` : 'Cliente de la mesa', ic: 'heart', sub: `Con su celular acumula ${num1(config.points_rate)}% de lo que consuma, como saldo para su próxima visita.`, fields: [{name: 'phone', label: 'Celular', type: 'tel', required: true, place: '9 1234 5678'}, {name: 'name', label: 'Nombre (opcional)'}], label: 'Asociar',
      save: async d => { const r = await post(`orders/${o.id}/customer`, {...d, ...(acc ? {seat: acc} : {})}), c = holder(r, acc || null); ctx.changed(r); toast(`${c.name} · ${money(c.points)} a favor`); }});
  }
  /** Con un producto, llega elegido; sin él, se marca en la hoja. */
  const rebate = l => orderPrice(ctx.order(), ctx.changed, l ? {items: [{line: l.id, qty: l.qty}]} : {});
  const move = () => { const m = sheet({title: `Cambiar ${ctx.order().title} a…`, ic: 'swap', body: html`<div class="opt">${ctx.tables().map(t => html`<button data-do="to" data-id="${t.id}">Mesa ${t.number} · ${t.seats} puestos</button>`)}</div>`, actions: {to: async el => { await act('move', {table: +el.dataset.id})(); m.close(); toast('Mesa cambiada'); }}}); };
  /** Mostrar la precuenta deja la mesa «Con precuenta». Si aún falta servir algo, la mesa sigue consumiendo. */
  const presented = () => { const o = ctx.order(); if (o?.status === 'open' && o.due && !o.lines.some(l => ['sent', 'cooking', 'ready'].includes(l.status))) return act('bill', {on: true})(); };
  function more() {
    const o = ctx.order();
    const s = sheet({title: o.title, ic: 'more', sub: o.label, body: html`<button class="btn full" data-do="customer">${icon('heart')}${holder(o, acc || null) ? `Cliente${acc ? ` de ${accName(acc)}` : ''}: ${holder(o, acc || null).name}` : acc ? `Asociar cliente a ${accName(acc)}` : 'Asociar cliente'}</button>
      ${ctx.tables ? html`<button class="btn full" data-do="move">${icon('swap')}Cambiar de mesa</button>` : ''}
      <button class="btn full" data-do="bill">${icon('doc')}${o.status === 'bill' ? 'Quitar la marca «Con precuenta»' : 'Marcar que ya tiene la precuenta'}</button>
      ${o.lines.some(l => l.left > 0) ? html`<button class="btn full" data-do="rebate">${icon('tag')}Cortesía o descuento${o.discount_pct ? ` (hoy ${o.discount_pct}% en toda la cuenta)` : ''}</button>` : ''}${o.discount_pct && can('price') ? html`<button class="btn full" data-do="undo">${icon('back')}Quitar el ${o.discount_pct}% de descuento</button>` : ''}
      <button class="btn full" data-do="print">${icon('print')}Imprimir precuenta${acc ? ` de ${accName(acc)}` : ''}</button>
      ${!o.due && !o.requests.length ? html`<button class="btn red full" data-do="release">${icon('out')}${o.table ? 'Liberar mesa' : 'Cerrar pedido'}</button>` : ''}`,
      actions: {print: () => { s.close(); return pickBill(n => { open(`/c/${o.token}/cuenta.pdf${n == null ? '' : `?cuenta=${n}`}`, '_blank', 'noopener'); return presented(); }); }, customer: () => { s.close(); customer(); }, bill: async () => { await act('bill')(); s.close(); }, release: async () => { await actions.release(); s.close(); }, rebate: () => { s.close(); rebate(); }, undo: async () => { const r = await post(`orders/${o.id}/price`, {kind: 'pct', value: 0, reason: 'Se quita el descuento', items: []}); s.close(); ctx.changed(r.order); }, move: () => { s.close(); move(); }}});
  }
  const actions = {
    find: el => { q = el.value; at = 0; ctx.draw(); }, add: el => pick(menu.byId[el.dataset.id], el.closest('.ord')), edit: el => customize(cart.items[el.dataset.i]),
    ask: el => { const r = ctx.order().asks.find(x => x.id === +el.dataset.id), full = {...r, due: ctx.order().due}; return el.dataset.v === 'use' ? useGrant(ctx.order(), r, ctx.changed) : el.dataset.v === 'cancel' ? post(`prices/${r.id}/cancel`).then(() => toast('Solicitud retirada')) : decide[el.dataset.v](full); },
    fireOne: async el => { ctx.changed(await post(`lines/${el.dataset.id}/fire`)); toast('Enviado'); },
    dec: el => { const i = cart.items[el.dataset.i]; if (--i.qty < 1) cart.items.splice(el.dataset.i, 1); touch(); }, inc: el => { const i = cart.items[el.dataset.i]; i.qty = Math.min(99, i.qty + 1); touch(); }, drop: el => { cart.items.splice(el.dataset.i, 1); touch(); },
    hold: () => { hold = !hold; ctx.draw(); }, submit,
    guests: el => act('edit', {guests: Math.max(1, Math.min(60, ctx.order().guests + +el.dataset.n))})(),
    waiter: el => act('edit', {waiter: +el.value})(), rename: () => formSheet({title: 'Nombre o referencia', ic: 'edit', values: ctx.order(), fields: [{name: 'label', label: 'Nombre', max: 80, place: 'Ej. Familia Gómez, cumpleaños'}], save: d => act('edit', d)()}),
    acc: el => { acc = +el.dataset.n; ctx.draw(); }, newAcc: () => accountForm(), editAcc: () => accountForm(accounts().find(a => a.n === acc)),
    serve: async el => { await act('serve', el.dataset.id ? {lines: [+el.dataset.id]} : {})(); toast('Entregado'); }, fire: async () => { const areas = new Set(ctx.order().lines.filter(l => l.held && !l.later).map(l => AREA[l.area])); await act('fire')(); toast(`Tiempo marchado a ${[...areas].join(' y ') || 'cocina'}`); }, accept: async () => { await act('accept')(); toast('Pedido confirmado'); }, attended: act('attended'),
    reject: async () => { if (await confirmSheet('¿Rechazar el pedido del cliente?', 'Avísale en la mesa para que elija otra cosa.', 'Rechazar')) await act('reject')(); },
    pay: async () => { if (cart.items.length && !await confirmSheet('Hay productos sin comandar', `${plural(units(cart.items), 'producto')} por ${money(sum(cart.items))} aún no se envían y no entrarán en el cobro.`, 'Cobrar lo enviado', false)) return; checkout(ctx.order(), r => ctx.changed(r), acc); }, qr: () => pickBill(async n => { await billQR(ctx.order(), n); await presented(); }),
    line: el => lineSheet(ctx.order().lines.find(l => l.id === +el.dataset.id)), more, back: () => ctx.close(),
    release: async () => { await act('release')(); cart = {items: []}; save(); toast(ctx.table() ? 'Mesa liberada' : 'Pedido cerrado'); ctx.close(); }, customer,
  };

  // --- Buscador: solo por nombre; las opciones aparecen al escribir ---
  const MAX = 8;
  /** Primero los nombres que empiezan con lo escrito, luego los que tienen una palabra que empieza así, luego el resto. */
  /** Opción de una variedad que se llama como lo buscado: escribir «fanta» encuentra la bebida en lata. */
  const flavor = p => { const words = norm(q).trim().split(/\s+/).filter(Boolean); return p.combo || !words.length || words.every(w => norm(p.name).includes(w)) ? null : asksOf(p, menu.groups).filter(g => g.variety).flatMap(g => g.options).find(o => words.every(w => norm(`${o.name} ${p.name}`).includes(w)) && words.some(w => norm(o.name).includes(w))); };
  const found = () => {
    const text = norm(q).trim(), words = text.split(/\s+/).filter(Boolean); if (!words.length) return [];
    const rank = p => { const n = norm(p.name); return n.startsWith(text) ? 0 : words.every(w => ` ${n}`.includes(` ${w}`)) ? 1 : 2; };
    return menu.products.filter(p => words.every(w => norm(p.name).includes(w)) || flavor(p)).map(p => [rank(p) + (p.available ? 0 : 3), p]).sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name, 'es')).map(x => x[1]);
  };
  function pick(p, el) {
    if (!p?.available) return;
    const want = flavor(p); q = ''; at = 0; const input = el?.querySelector('[data-input=find]');
    if (input) { input.value = ''; input.focus(); }
    ctx.draw(); add(p, want && !want.out ? want.id : null);
  }
  const finder = () => {
    const rows = found(), top = rows.slice(0, MAX);
    return html`<div class="finder"><label class="search">${icon('search')}<input class="in" type="search" enterkeyhint="done" autocomplete="off" autocorrect="off" spellcheck="false" role="combobox" aria-expanded="${!!q.trim()}" aria-controls="hits" data-input="find" value="${q}" placeholder="Escribe el nombre del producto" aria-label="Buscar producto por nombre"></label>
      ${q.trim() ? html`<div class="hits" id="hits" role="listbox">${top.map((p, n) => { const qty = units(cart.items.filter(i => i.product === p.id)); return html`<button type="button" role="option" aria-selected="${n === at}" class="hit ${n === at ? 'on' : ''}" data-key="h${p.id}" data-do="add" data-id="${p.id}" ${p.available ? '' : html`disabled`}><span class="grow"><b>${p.name}</b>${flavor(p) ? html`<small>${flavor(p).name}${flavor(p).out ? ' · agotado' : ''}</small>` : p.promo ? html`<small>${p.promo}</small>` : ''}</span>${qty ? html`<span class="pill blue">x${qty}</span>` : ''}<strong class="num">${p.available ? money(p.final) : 'Agotado'}</strong></button>`; })}${rows.length > MAX ? html`<p>${plural(rows.length - MAX, 'opción', 'opciones')} más: sigue escribiendo para acotar.</p>` : rows.length ? '' : html`<p>Ningún producto se llama «${q.trim()}».</p>`}</div>` : ''}</div>`;
  };

  // --- Comanda ---
  /** Solicitud de rebaja en curso: quien la pidió ve su estado y quien autoriza puede responderla aquí. */
  const askNote = r => { const mine = r.user === me.id, ok = r.status === 'granted'; return html`<div class="note ${ok ? 'green' : 'amber'}" style="display:grid;gap:8px" data-key="q${r.id}"><span><strong>${ok ? mine ? 'Puedes editar el precio' : `${r.by} puede editar el precio` : `${mine ? 'Pediste' : `${r.by} pide`} una rebaja`}</strong><br>${whatFor(r)} · ${howMuch(r)}. ${r.reason}</span><div class="row wrap" style="gap:6px">${ok ? mine ? html`<button class="btn pri sm" data-do="ask" data-v="use" data-id="${r.id}">${icon('edit')}Editar precio</button>` : '' : can('price') ? html`<button class="btn go sm" data-do="ask" data-v="approve" data-id="${r.id}">${icon('check')}Aprobar</button><button class="btn sm" data-do="ask" data-v="change" data-id="${r.id}">Modificar</button><button class="btn sm" data-do="ask" data-v="grant" data-id="${r.id}">Dar permiso</button><button class="btn sm" data-do="ask" data-v="reject" data-id="${r.id}">Rechazar</button>` : mine ? html`<span class="grow small">Esperando respuesta · ${since(r.at)}</span><button class="btn sm" data-do="ask" data-v="cancel" data-id="${r.id}">Retirar</button>` : ''}</div></div>`; };
  function lines(o) {
    const drafts = cart.items.map((i, n) => ({i, n})).filter(({i}) => !acc || inAcc(i, acc)), sent = shown(o?.lines || []), gone = shown(o?.voided || []), many = accounts().length && !acc;
    return html`<div class="lines">${(o?.asks || []).map(askNote)}${o?.requests.length ? html`<div class="note amber" style="display:grid"><strong>Pedido por QR, por confirmar</strong>${o.requests.map(l => html`<span>${l.qty} × ${l.name}${l.mods.length || l.note ? ` (${[...l.mods, l.note].filter(Boolean).join(', ')})` : ''}</span>`)}<div class="row"><button class="btn sm" data-do="reject">Rechazar</button><button class="btn pri sm grow" data-do="accept">Confirmar y enviar</button></div></div>` : ''}
      ${drafts.map(({i, n}) => { const p = menu.byId[i.product], mods = options().filter(x => i.mods.includes(x.id)).map(x => x.name), areas = [...new Set((i.parts || [i]).map(u => AREA[menu.area[menu.byId[u.product]?.station]]).filter(Boolean))]; return html`<article class="ln new" data-key="d${n}-${i.product}"><div class="row"><button class="n grow" data-do="edit" data-i="${n}" ${p ? '' : html`disabled`}><b>${p?.name || 'Ya no está en la carta'}</b><small>${money(unit(i))} c/u${many && i.seat ? ` · ${accName(i.seat)}` : ''}</small>${mods.length || i.note ? html`<em>${[...mods, i.note].filter(Boolean).join(' · ')}</em>` : ''}${i.parts ? html`<span class="parts">${i.parts.map(u => html`<span>${menu.byId[u.product]?.name}${[...options().filter(x => u.mods.includes(x.id)).map(x => x.name), u.note].filter(Boolean).map(x => html` · <em>${x}</em>`)}${many && u.seat ? ` · ${accName(u.seat)}` : ''}${u.later ? html` <b class="pill violet">Después</b>` : ''}</span>`)}</span>` : ''}</button>
          <div class="step sm"><button data-do="dec" data-i="${n}" aria-label="Quitar uno">${icon('minus')}</button><b>${i.qty}</b><button data-do="inc" data-i="${n}" aria-label="Agregar uno">${icon('plus')}</button></div><strong class="num strong">${money(unit(i) * i.qty)}</strong></div>
          <div class="row between"><span class="pill amber">Por comandar · ${areas.join(' y ') || '—'}</span><span class="row" style="gap:4px"><button class="btn sm" data-do="edit" data-i="${n}" style="min-height:30px">${icon('edit')}${i.parts ? 'Unidades' : 'Nota'}</button><button class="btn sm icon" data-do="drop" data-i="${n}" style="min-height:30px" aria-label="Eliminar">${icon('trash')}</button></span></div></article>`; })}
      ${sent.map(l => { const [label, tone, ic] = lineState(l), ready = l.status === 'ready'; return html`<article class="ln ${ready ? 'rdy' : ''}" data-key="l${l.id}"><div class="row"><button class="n grow" data-do="line" data-id="${l.id}"><b>${l.name}</b><small>${l.combo ? `Del combo ${l.combo}` : `${money(l.price)} c/u`}${l.base != null && l.left > 0 ? ` · antes ${money(l.base)}` : ''}${many && l.seat ? ` · ${accName(l.seat)}` : ''}${l.promo ? ` · ${l.promo}` : ''}</small>${l.mods.length || l.note ? html`<em>${[...l.mods, l.note].filter(Boolean).join(' · ')}</em>` : ''}</button><span class="pill blue">x${l.qty}</span><strong class="num strong">${l.base != null && !l.price ? html`<span class="pill green">Cortesía</span>` : money(l.net)}</strong></div>
          <div class="row between">${l.remake && l.status !== 'served' ? html`<span class="pill ${l.fix ? 'violet' : 'red'}">${l.fix ? 'Arreglo' : 'Reposición'}</span>` : ''}<span class="pill ${tone}">${icon(ic)}${label}${l.held || l.status === 'served' ? '' : html` · ${since(ready ? l.ready_at : l.started_at || l.at)}`}</span>${l.later && can('floor') ? html`<button class="btn pri sm" style="min-height:32px" data-do="fireOne" data-id="${l.id}">${icon('send')}Enviar ahora</button>` : ready && can('floor') ? html`<button class="btn go sm" style="min-height:32px" data-do="serve" data-id="${l.id}">${icon('check')}Servir</button>` : l.status === 'served' && can('floor') ? html`${l.left <= 0 ? html`<span class="pill green" style="margin-left:auto">${icon('check')}Pagado</span>` : ''}<button class="btn sm" style="min-height:32px" data-do="line" data-id="${l.id}">${icon('back')}Devolver</button>` : l.left <= 0 ? html`<span class="pill green">${icon('check')}Pagado</span>` : ''}</div></article>`; })}
      ${gone.map(l => html`<article class="ln off" data-key="v${l.id}"><div class="row"><div class="n grow"><b><s>${l.name}</s></b>${many && l.seat ? html`<small>${accName(l.seat)}</small>` : ''}${l.mods.length || l.note ? html`<small>${[...l.mods, l.note].filter(Boolean).join(' · ')}</small>` : ''}</div><span class="pill">x${l.qty}</span><s class="num">${money(l.amount)}</s></div>
          <div class="row wrap" style="gap:6px">${l.returned ? html`<span class="pill amber">${icon('back')}Devuelto · no se cobra</span>` : html`<span class="pill red">${icon('x')}Anulado · no se cobra</span>`}<small>${[l.reason, ctx.names()[l.by], l.at && time(l.at)].filter(Boolean).join(' · ')}</small></div></article>`)}
      ${drafts.length + sent.length + gone.length + (o?.requests.length || 0) ? '' : empty('book', acc ? `${accName(acc)} no tiene consumos` : 'Comanda vacía', shut() ? 'No se pueden agregar productos por ahora.' : 'Escribe arriba el nombre de un producto para agregarlo.')}</div>`;
  }
  const shut = () => ctx.closed?.();
  function foot(o) {
    const all = cart.items, sent = shown(o?.lines || []), due = sent.reduce((t, l) => t + l.due, 0), paid = sent.reduce((t, l) => t + l.net - l.due, 0), save_ = sent.reduce((t, l) => t + l.gross - l.net, 0);
    const total = due + (acc ? all.reduce((t, i) => t + share(i, acc), 0) : sum(all)), courses = new Set(all.flatMap(i => i.parts || [i]).map(i => menu.byId[i.product]?.course).filter(Boolean)), ready = (o?.lines || []).filter(l => l.status === 'ready').length, table = ctx.table();
    return html`<div class="ot">${o?.lines.some(l => l.held && !l.later) ? html`<button class="btn tint full sm" data-do="fire">${icon('fire')}Marchar siguiente tiempo</button>` : ''}${ready > 1 && can('floor') ? html`<button class="btn go full sm" data-do="serve">${icon('check')}Servir los ${ready} listos</button>` : ''}
      ${courses.size > 1 ? html`<label class="check" style="min-height:40px;padding:6px 12px"><span class="grow">Enviar por tiempos<small>Primero entradas; tú marchas lo siguiente.</small></span><input type="checkbox" data-change="hold" ${hold ? html`checked` : ''}></label>` : ''}
      <div class="hide-m" style="display:grid;gap:4px"><div class="tl"><span>${acc ? `Subtotal ${accName(acc)}` : 'Subtotal'}</span><span class="num">${money(total)}</span></div>${save_ ? html`<div class="tl ok"><span>Promociones y descuentos</span><span class="num">−${money(save_)}</span></div>` : ''}${paid ? html`<div class="tl"><span>Ya pagado</span><span class="num">${money(paid)}</span></div>` : ''}${table ? html`<div class="tl"><span>Propina sugerida (${config.tip_rate}%)</span><span class="num">${money(tip(total))}</span></div>` : ''}</div>
      <div class="tl tt"><span>${acc ? 'Total de la cuenta' : 'Total a cobrar'}</span><b class="num">${money(total + (table ? tip(total) : 0))}</b></div>
      <div class="row" style="gap:8px"><button class="btn pri lg grow" data-do="submit" ${all.length && !shut() ? '' : html`disabled`}>${icon('send')}${all.length ? `Enviar (${units(all)})` : 'Enviar comanda'}</button>${can('charge', 'cash') ? html`<button class="btn go lg grow" data-do="pay" ${o && !ctx.closed?.() && sent.some(l => l.left > 0) ? '' : html`disabled`}>${icon('card')}Cobrar${due ? ` ${money(due)}` : ''}</button>` : ''}</div>
      ${o ? html`<div class="row" style="gap:8px"><button class="btn tint sm grow" data-do="qr" ${o.lines.length ? '' : html`disabled`}>${icon('qr')}Precuenta QR</button>${!o.due && !o.requests.length ? html`<button class="btn sm grow" data-do="release">${icon('out')}${o.table ? 'Liberar mesa' : 'Cerrar'}</button>` : ''}<button class="btn sm" data-do="more">${icon('more')}Opciones</button></div>` : ''}</div>`;
  }
  return {
    actions, busy: () => cart.items.length > 0,
    /** En computador el cursor queda listo para escribir; en celular no se abre el teclado sin pedirlo. */
    focus: root => { if (!phone.matches && !ctx.order()?.lines.length) root.querySelector('[data-input=find]')?.focus(); },
    /** Flechas para elegir, Enter para agregar, Escape para limpiar. */
    key: e => {
      if (e.target.dataset?.input !== 'find' || !q.trim()) return;
      const rows = found().slice(0, MAX);
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (rows.length) at = (at + (e.key === 'ArrowDown' ? 1 : rows.length - 1)) % rows.length; ctx.draw(); }
      else if (e.key === 'Enter') { e.preventDefault(); pick(rows[at], e.target.closest('.ord')); }
      else if (e.key === 'Escape') { e.preventDefault(); q = e.target.value = ''; at = 0; ctx.draw(); }
    },
    render() {
      const o = ctx.order(), t = ctx.table(), per = o && o.guests ? o.net / o.guests : 0;
      if (acc && !accounts().some(a => a.n === acc)) acc = 0;
      return html`<section class="ord" aria-label="${o?.title || 'Pedido'}"><div class="oh"><div class="row" style="align-items:flex-start"><span class="mesa">${t ? html`<small>MESA</small>${t.number}` : icon('bag')}</span>
          <div class="grow" style="display:grid;gap:5px"><div class="row" style="gap:6px"><h2 class="cut">${o ? o.label || o.title : ctx.title}</h2>${o ? html`<button class="pen" data-do="rename" aria-label="Cambiar nombre" title="Cambiar nombre">${icon('edit')}</button>` : ''}${o?.status === 'bill' ? html`<span class="pill violet">Con precuenta</span>` : ''}</div>
            ${o ? html`<div class="meta">${t ? html`<span>${icon('users')}<button data-do="guests" data-n="-1" aria-label="Un comensal menos" class="strong" style="padding:0 5px">−</button>${o.guests} de ${t.seats}<button data-do="guests" data-n="1" aria-label="Un comensal más" class="strong" style="padding:0 5px">+</button></span>` : ''}<span class="t">${icon('clock')}${since(o.opened_at)}</span>${t && o.net ? html`<span class="ok">${money(per)} por persona</span>` : ''}</div>` : html`<span class="small mute">Pedido nuevo</span>`}</div>
          <button class="btn icon sm" data-do="back" aria-label="Cerrar">${icon('x')}</button></div>
        ${o ? html`<div class="row" style="gap:8px"><span class="small mute strong">Garzón</span><select class="in mini grow" data-change="waiter" aria-label="Garzón">${opts([...ctx.waiters(), ...(ctx.waiters().some(w => w.id === o.waiter) || !o.waiter ? [] : [{id: o.waiter, name: ctx.names()[o.waiter]}])], o.waiter, o.waiter ? null : 'Sin asignar')}</select>${o.customer ? html`<span class="pill violet">${icon('heart')}${o.customer.name.split(' ')[0]}</span>` : html`<button class="btn sm icon" data-do="customer" aria-label="Asociar cliente">${icon('heart')}</button>`}</div>` : ''}
        ${o?.call ? html`<div class="note amber" style="align-items:center;padding:8px 12px">${icon('bell')}<strong class="grow">${o.call}</strong><button class="btn sm" data-do="attended">Atendido</button></div>` : ''}${o?.customer?.allergies ? html`<div class="note red" style="padding:8px 12px">${icon('alert')}Alergia: ${o.customer.allergies}</div>` : ''}
        ${o && t ? html`<div class="accs" aria-label="Cuentas separadas">${accounts().length ? html`<button class="acc ${acc ? '' : 'on'}" data-do="acc" data-n="0">Toda la mesa</button>${accounts().map(a => html`<button class="acc ${acc === a.n ? 'on' : ''}" data-do="${acc === a.n ? 'editAcc' : 'acc'}" data-n="${a.n}" ${acc === a.n ? html`aria-label="Cambiar nombre de ${a.name}" title="Cambiar nombre"` : ''}>${acc === a.n ? icon('edit') : ''}${a.name}<small class="num">${money(o.lines.filter(l => l.seat === a.n).reduce((s, l) => s + l.net, 0) + cart.items.reduce((s, i) => s + share(i, a.n), 0))}</small></button>`)}` : ''}<button class="acc add" data-do="newAcc">${icon('plus')}${accounts().length ? 'Cuenta' : 'Dividir cuenta'}</button></div>${acc ? html`<span class="small mute">Toca otra vez «${accName(acc)}» para cambiar su nombre.</span>` : ''}` : ''}</div>
        ${shut() ? html`<div class="note amber" style="margin:11px 14px">${icon('lock')}<span><strong>La caja está cerrada.</strong> No se puede comandar ni cobrar hasta abrirla.</span></div>` : finder()}${lines(o)}${foot(o)}</section>`;
    },
  };
}

/** Cliente de la mesa (`null`) o de una cuenta separada. */
const holder = (o, seat) => seat == null ? o.customer : o.members.find(m => m.seat === seat);
export async function billQR(o, seat = null) {
  const {url, svg} = await get(`orders/${o.id}/qr`, seat == null ? null : {cuenta: seat}), due = o.lines.filter(l => seat == null || l.seat === seat).reduce((t, l) => t + l.due, 0), name = seat == null ? '' : ` · ${o.accounts.find(a => a.n === seat)?.name || 'Sin asignar'}`, sugg = Math.floor((2 * due * config.tip_rate + 100) / 200), who = holder(o, seat), pts = who?.redeem ? Math.min(who.points, due) : 0;
  sheet({title: `Precuenta de ${o.title}${name}`, ic: 'qr', sub: 'El cliente ve el detalle, los descuentos y la propina; consulta y usa sus puntos, y puede dejar su evaluación.', body: html`<div class="qr" data-keep></div><div class="stack" style="gap:5px"><div class="row between"><span>Consumo</span><span class="num">${money(due)}</span></div>${config.tip_rate ? html`<div class="row between"><span>Propina sugerida (${config.tip_rate}%)</span><span class="num">${money(sugg)}</span></div>` : ''}${pts ? html`<div class="row between ok strong"><span>Puntos de ${who.name}</span><span class="num">−${money(pts)}</span></div>` : ''}<div class="row between"><strong class="strong">Total</strong><strong class="big num">${money(due + sugg - pts)}</strong></div></div>`,
    foot: html`<a class="btn" href="${url}" target="_blank" rel="noopener">${icon('eye')}Abrir</a><button class="btn pri" data-do="_close">Listo</button>`}).el.querySelector('.qr').innerHTML = svg;
}

/** Paso «Abrir mesa»: personas y referencia antes de comandar. */
export function openTableSheet(t, waiters, me, done) {
  const d = {guests: Math.min(t.seats, 4), label: '', waiter: waiters.some(w => w.id === me) ? me : ''};
  sheet({title: `Abrir mesa ${t.number}`, ic: 'table', tag: html`<span class="pill green">Libre</span>`, sub: `${t.room_name} · capacidad sugerida: ${plural(t.seats, 'persona')}`,
    body: () => html`<div class="field"><span>¿Cuántas personas?</span><div class="row"><button class="btn icon" data-do="n" data-n="-1" aria-label="Menos">${icon('minus')}</button><output class="in" style="display:grid;place-items:center;font:800 20px var(--disp)">${d.guests}</output><button class="btn icon" data-do="n" data-n="1" aria-label="Más">${icon('plus')}</button></div>
        <div class="pick" style="margin-top:4px">${[1, 2, 4, 6, 8].map(n => html`<label><input type="radio" name="g" data-change="set" value="${n}" ${d.guests === n ? html`checked` : ''}><span>${n === 8 ? '8+' : n}</span></label>`)}</div>${d.guests > t.seats ? html`<small class="warn">Supera los ${t.seats} puestos de la mesa.</small>` : ''}</div>
      <label class="field"><span>Nombre del cliente o referencia</span><input class="in" data-input="label" value="${d.label}" maxlength="80" placeholder="Ej. Familia Gómez, cumpleaños"></label>
      <label class="field"><span>Garzón</span><select class="in" data-change="waiter">${opts(waiters, d.waiter, d.waiter ? null : 'Sin asignar')}</select></label>`,
    foot: html`<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" data-do="ok">${icon('play')}Abrir mesa e iniciar pedido</button>`,
    actions: s => ({n: el => { d.guests = Math.max(1, Math.min(60, d.guests + +el.dataset.n)); s.draw(); }, set: el => { d.guests = +el.value; s.draw(); }, label: el => { d.label = el.value; }, waiter: el => { d.waiter = +el.value; }, ok: async () => { const o = await post('orders/open', {table: t.id, ...d}); s.close(); await done(o); }})});
}
