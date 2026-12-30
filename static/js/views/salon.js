import {formSheet, get, html, icon, mins, money, post, sheet, since, toast, empty, plural} from '../core.js';
import {can} from '../app.js';
import {cartCount, lineState} from './_orden.js';
import {signList} from './_listas.js';
import {back, full, fullActions, mountFull} from './_pantalla.js';
import {myShift} from './_cierre.js';
import {closedRoom, floorDesk, phoneAccess, tableState} from './_mesas.js';

/** Sillas repartidas según el largo de cada lado y con un ancho que siempre cabe. Si hay más comensales que puestos, se suman sillas. */
function seats(t, taken) {
  const n = Math.min(40, Math.max(t.seats, taken)), out = [], GAP = 8, EDGE = 12;
  const put = (x, y, r, size, order) => out.push({x, y, r, size, order});
  if (t.shape === 'circle') {
    const radius = t.w / 2 + GAP, size = Math.min(26, 2 * Math.PI * (radius - 5) / n - 4);
    for (let i = 0; i < n; i++) { const a = i / n * 2 * Math.PI; put(t.w / 2 + Math.sin(a) * radius, t.h / 2 - Math.cos(a) * radius, a * 180 / Math.PI, size, i); }
  } else {
    const wide = t.w >= t.h, long = Math.max(t.w, t.h) - 2 * EDGE, short = Math.min(t.w, t.h) - 2 * EDGE, sides = [{len: long, n: 0}, {len: long, n: 0}, {len: short, n: 0}, {len: short, n: 0}];
    // Cada silla va al lado donde queda más espacio libre; en empate, primero los lados largos.
    for (let i = 0; i < n; i++) sides.reduce((a, b) => b.len / (b.n + 1) > a.len / (a.n + 1) + .01 ? b : a).n++;
    const size = Math.min(26, ...sides.filter(s => s.n).map(s => s.len / s.n - 4));
    sides.forEach((s, k) => { for (let i = 0; i < s.n; i++) {
      const at = EDGE + (i + .5) / s.n * s.len, far = k % 2, flat = (k < 2) === wide;
      flat ? put(at, far ? t.h + GAP : -GAP, far ? 180 : 0, size, i * 4 + k) : put(far ? t.w + GAP : -GAP, at, far ? 90 : 270, size, i * 4 + k);
    } });
    out.sort((a, b) => a.order - b.order); // se ocupan frente a frente
  }
  return out.map((c, i) => html`<i class="seat ${i < taken ? 'on' : ''} ${i >= t.seats ? 'extra' : ''}" style="left:${(c.x - 2).toFixed(1)}px;top:${(c.y - 2).toFixed(1)}px;width:${Math.max(6, c.size).toFixed(1)}px;rotate:${Math.round(c.r)}deg"></i>`);
}
/** Agranda la mesa solo si sus puestos no caben con sillas de tamaño cómodo. */
function fit(t) {
  const up = v => Math.min(400, Math.ceil(v / 10) * 10);
  if (t.shape === 'circle') t.w = t.h = Math.max(t.w, up(t.seats * 24 / Math.PI - 6));
  else { const missing = t.seats * 24 - 2 * (t.w + t.h - 48); if (missing > 0) t[t.w >= t.h ? 'w' : 'h'] = up(Math.max(t.w, t.h) + missing / 2); }
}

export default ({draw, reload, root}) => {
  let s, room = +localStorage.room || 0, editing = null, off;
  const d = floorDesk({draw, reload, root}), {orderOf, bookingOf, openTable} = d;
  const view = {
    topics: ['salon', 'kitchen', 'menu'], ticks: true, layout: () => 'flush',
    async load() { await d.load(); s = d.s; if (!s.rooms.some(r => r.id === room)) room = s.rooms[0]?.id; },
    render() {
      const {sel, panel} = d;
      if (!s.tables.length && !editing) return html`<div style="margin:auto;padding:20px">${empty('table', 'Aún no hay mesas', can('menu') ? 'Dibuja tu salón para comenzar.' : 'Pide a un administrador que cree el plano.', can('menu') && html`<button class="btn pri" data-do="plan">Crear plano</button>`)}</div>`;
      const list = (editing?.tables || s.tables).filter(t => t.room === room), busy = s.tables.filter(t => orderOf(t.id)), guests = busy.reduce((n, t) => n + orderOf(t.id).guests, 0);
      const rich = list.map(t => { const o = orderOf(t.id); return {t, o, st: tableState(t, o, bookingOf(t.id), d.paidOf(t.id))}; });
      const w = Math.max(600, ...list.map(t => t.x + t.w)) + 40, h = Math.max(420, ...list.map(t => t.y + t.h)) + 40;
      const zoom = editing ? 1 : Math.max(.6, Math.min(1, (root.clientWidth - (panel ? 446 : 16)) / w)); // todo el plano visible al abrir una mesa
      const live = busy.map(t => orderOf(t.id)), sales = live.reduce((n, o) => n + o.net, 0), avg = l => l.length ? l.reduce((a, b) => a + b, 0) / l.length : 0, cooking = s.orders.flatMap(o => o.lines.filter(l => !l.held && ['sent', 'cooking', 'ready'].includes(l.status))).length;
      const bar = () => document.body.classList.contains('mono') ? html`<div class="kbar">${back()}</div>` : '';
      const kpi = (ic, label, value) => html`<div><i>${icon(ic)}</i><p><span>${label}</span><b class="num">${value}</b></p></div>`;
      if (!s.cash_open && !editing) return html`<section class="floor">${bar()}${closedRoom(s.orders.filter(o => o.table), s.shift, can('menu') ? html`<button class="btn lg hide-m" data-do="plan">${icon('edit')}Editar plano</button>` : '')}</section>${panel ? html`<aside class="panel">${panel.render()}</aside>` : ''}`;
      const reg = s.rooms.find(r => r.id === room)?.register, shut = !editing && !d.isOpen(reg);
      return html`<section class="floor">${bar()}${editing ? '' : html`<div class="kpis">${kpi('table', 'Ocupación', `${busy.length} de ${s.tables.length}`)}${kpi('users', 'Comensales ahora', guests)}${kpi('users', 'Comensales del turno', s.guests)}${s.sold_today == null ? kpi('cash', 'Ventas en curso', money(sales)) : kpi('cash', 'Ventas de hoy', money(s.sold_today))}${kpi('doc', 'Ticket promedio', money(avg(live.filter(o => o.net).map(o => o.net))))}${kpi('clock', 'Tiempo promedio', `${Math.round(avg(live.map(o => mins(o.opened_at))))} min`)}</div>`}<div class="bar-top">${s.rooms.length > 1 || editing ? html`<div class="chips grow">${s.rooms.map(r => html`<button class="chip ${r.id === room ? 'on' : ''}" data-do="room" data-id="${r.id}">${r.name}<span class="small">${s.tables.filter(t => t.room === r.id && orderOf(t.id)).length}/${s.tables.filter(t => t.room === r.id).length}</span></button>`)}</div>` : html`<span class="grow"></span>`}
          ${editing ? html`<button class="btn" data-do="addRoom">${icon('plus')}Salón</button><button class="btn" data-do="addTable">${icon('plus')}Mesa</button><button class="btn" data-do="cancel">Cancelar</button><button class="btn pri" data-do="save">Guardar plano</button>`
          : html`<button class="btn sm ${cooking ? 'tint' : ''}" data-do="progress">${icon('fire')}En curso<b class="num">${cooking}</b></button>${can('floor') ? html`<button class="btn sm" data-do="shift">${icon('star')}Mi turno</button>` : ''}<button class="btn sm icon" data-do="phone" aria-label="Comandero en el teléfono" title="Comandero en el teléfono">${icon('phone')}</button>${full()}${can('menu') ? html`<button class="btn sm hide-m" data-do="plan">${icon('edit')}Editar plano</button><button class="btn sm pri hide-m" data-do="newTable">${icon('plus')}Nueva mesa</button>` : ''}`}</div>
        ${shut ? closedRoom(s.orders.filter(o => o.table && list.some(t => t.id === o.table)), s.shift, '', d.regName(reg)) : html`<div class="canvas-wrap"><div class="canvas ${editing ? 'editing' : ''}" style="width:${w}px;height:${h}px;zoom:${zoom}">${rich.map(({t, o, st}) => html`<button class="tbl ${t.shape} t-${editing ? 'free' : st.c} ${sel === t.id ? 'sel' : ''}" data-key="t${t.id ?? t.tmp}" ${editing ? html`data-drag="${t.id ?? t.tmp}"` : html`data-do="open" data-id="${t.id}"`} style="left:${t.x}px;top:${t.y}px;width:${t.w}px;height:${t.h}px" aria-label="Mesa ${t.number}, ${st.l}">${seats(t, editing ? 0 : o?.guests || 0)}
            <b>${t.number}</b>${editing ? html`<span>${plural(t.seats, 'puesto')}</span><i class="grip" data-grip></i>` : html`<span class="${st.c === 'booked' ? 'cut' : ''}" style="max-width:100%">${st.l}</span>${o ? html`<span class="mute num">${o.guests}p · ${mins(o.opened_at)}′${t.h > 95 ? html`<br>${money(o.net)}` : ''}</span>` : html`<span class="mute">${st.c === 'paid' ? 'Por limpiar' : plural(t.seats, 'puesto')}</span>${st.c === 'free' && t.h > 95 ? html`<span class="small" style="color:var(--brand-d)">+ Abrir mesa</span>` : ''}`}${st.flag ? html`<i class="flag ${st.tone || ''}" style="font-style:normal">${icon(st.flag)}${st.t}′</i>` : cartCount('t' + t.id) ? html`<i class="flag" style="font-style:normal;background:#B45309">Sin enviar</i>` : ''}`}</button>`)}</div></div>`}
        </section>${panel && !editing ? html`<aside class="panel">${panel.render()}</aside>` : ''}`;
    },
    actions: {
      ...fullActions(draw),
      room: el => { room = +el.dataset.id; localStorage.room = room; draw(); },
      sign: el => signList(el.dataset.id, reload), open: el => d.tap(+el.dataset.id), phone: phoneAccess, shift: () => myShift(),
      newTable: () => { view.actions.plan(); if (s.rooms.length) view.actions.addTable(); },
      progress: () => { const x = sheet({title: 'Pedidos en curso', ic: 'fire', sub: 'Lo que cocina y barra tienen pendiente, por mesa.', body: () => { const rows = s.orders.map(o => ({o, ls: o.lines.filter(l => !l.held && ['sent', 'cooking', 'ready'].includes(l.status))})).filter(r => r.ls.length).sort((a, b) => a.ls[0].at < b.ls[0].at ? -1 : 1);
        return rows.length ? html`${rows.map(({o, ls}) => html`<article class="card stack" style="gap:8px"><div class="row between"><h3>${o.title}</h3><span class="small mute">${since(ls[0].at)}</span></div>${ls.map(l => { const [label, tone, ic] = lineState(l); return html`<div class="row between"><span class="strong">${l.qty} × ${l.name}</span><span class="pill ${tone}">${icon(ic)}${label}</span></div>`; })}${o.table ? html`<button class="btn sm" data-do="see" data-id="${o.table}">Ver comanda</button>` : ''}</article>`)}` : empty('check', 'Todo entregado', 'No hay platos ni bebidas pendientes.'); }, actions: {see: async el => { x.close(); await openTable(+el.dataset.id); }}}); },
      plan: () => { d.sel = d.panel = null; editing = {tables: structuredClone(s.tables), remove: []}; if (!s.rooms.length) view.actions.addRoom(); draw(); }, cancel: () => { editing = null; draw(); },
      addRoom: () => formSheet({title: 'Nuevo salón', ic: 'table', fields: [{name: 'name', label: 'Nombre', required: true, place: 'Ej. Terraza'}, {name: 'channel', label: 'Centro de costo', type: 'select', options: [['salon', 'Salón'], ['barra', 'Barra'], ['evento', 'Eventos privados']]}], save: async d => { const r = await post('crud/room', {...d, position: s.rooms.length}); s.rooms.push(r); room = r.id; draw(); }}),
      addTable: () => tableForm({room, tmp: 'n' + Date.now(), x: 40, y: 40, w: 140, h: 110, seats: 4, shape: 'square', number: String(Math.max(0, ...editing.tables.map(t => +t.number || 0)) + 1)}, true),
      save: async () => { await post('layout', editing); editing = null; await reload(); toast('Plano guardado'); },
    },
    mounted() {
      off = mountFull(draw);
      root.onkeydown = e => d.panel?.key(e);
      root.onpointerdown = e => {
        const el = e.target.closest('[data-drag]'); if (!el || !editing) return;
        const t = editing.tables.find(x => String(x.id ?? x.tmp) === el.dataset.drag), grip = e.target.closest('[data-grip]'), sx = e.clientX, sy = e.clientY, o = {...t}; let moved = false;
        el.setPointerCapture(e.pointerId);
        const snap = v => Math.round(v / 10) * 10;
        const mv = ev => { const dx = ev.clientX - sx, dy = ev.clientY - sy; if (Math.abs(dx) + Math.abs(dy) > 5) moved = true; if (grip) { t.w = Math.max(70, Math.min(400, snap(o.w + dx))); t.h = t.shape === 'circle' ? t.w : Math.max(70, Math.min(400, snap(o.h + dy))); } else { t.x = Math.max(0, snap(o.x + dx)); t.y = Math.max(0, snap(o.y + dy)); } draw(); };
        const up = () => { el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up); moved ? draw() : tableForm(t); };
        el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
      };
    },
  };
  function tableForm(t, isNew) {
    formSheet({title: isNew ? 'Nueva mesa' : `Mesa ${t.number}`, ic: 'table', sub: 'Arrástrala en el plano para ubicarla; la esquina azul cambia su tamaño.', values: t, fields: [{name: 'number', label: 'Número', required: true, half: true, max: 10}, {name: 'seats', label: 'Puestos', type: 'number', half: true, hint: 'La mesa crece si no caben.'}, {name: 'shape', label: 'Forma', type: 'seg', options: [['square', 'Rectangular'], ['circle', 'Redonda']]}],
      save: async d => { const was = t.shape; Object.assign(t, d, {seats: Math.max(1, Math.min(40, +d.seats || 1))}); if (t.shape === 'circle' && (was !== 'circle' || t.w !== t.h)) t.w = t.h = Math.round((t.w + t.h) / 20) * 10; fit(t); if (isNew) editing.tables.push(t); draw(); },
      remove: isNew ? null : async () => { editing.tables = editing.tables.filter(x => x !== t); if (t.id) editing.remove.push(t.id); draw(); }});
  }
  view.actions = new Proxy(view.actions, {get: (own, name) => own[name] || d.panel?.actions[name]});
  view.stop = () => { off?.(); root.onpointerdown = root.onkeydown = null; };
  return view;
};
