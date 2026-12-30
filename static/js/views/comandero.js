// Comandero del teléfono: mesas y comandas en listas, sin plano. Todo lo que un garzón necesita para trabajar con una mano.
import {empty, html, icon, mins, money, norm, plural, post, seg, toast} from '../core.js';
import {can, me} from '../app.js';
import {play} from '../sound.js';
import {cartCount} from './_orden.js';
import {signList} from './_listas.js';
import {closedRoom, floorDesk, phoneAccess, tableState} from './_mesas.js';
import {myShift} from './_cierre.js';
import {passCard, passGroups} from './_pase.js';

const LANES = [['ready', 'Para llevar ahora'], ['cooking', 'Parte lista'], ['sent', 'En preparación']];
export default ({draw, reload, root}) => {
  let tab = 'mesas', room = 0, mine = localStorage.cmdMine === '1', q = '', pushed = false;
  // El botón «atrás» del teléfono cierra la mesa abierta en vez de salir del comandero.
  const d = floorDesk({draw, reload, root, tickets: true,
    opened: () => { if (!pushed) { pushed = true; history.pushState({mesa: 1}, ''); } },
    closed: () => { if (pushed) { pushed = false; history.back(); } }});
  const back = () => {
    if (!pushed) return;
    const top = [...document.querySelectorAll('dialog[open]')].at(-1);
    if (top) { top.close(); history.pushState({mesa: 1}, ''); return; }
    pushed = false; d.close();
  };
  const first = id => (d.s.names[id] || '').split(' ')[0];

  function row({t, o, st}) {
    const ready = o.lines.filter(l => l.status === 'ready').map(l => l.id), units = o.lines.reduce((n, l) => n + l.qty, 0), cart = cartCount('t' + t.id), held = o.lines.some(l => l.held && !l.later), later = o.lines.filter(l => l.later).length;
    return html`<article class="mrow t-${st.c}" data-key="m${t.id}"><button data-do="open" data-id="${t.id}" aria-label="Mesa ${t.number}, ${st.l}"><b class="no">${t.number}</b>
        <span class="grow"><span class="row between"><strong class="cut">${o.label || `Mesa ${t.number}`}</strong><strong class="num">${money(o.due)}</strong></span>
          <span class="meta"><span>${icon('users')}${o.guests}</span><span>${icon('clock')}${mins(o.opened_at)} min</span>${units ? html`<span>${icon('list')}${plural(units, 'producto')}</span>` : ''}${o.waiter && o.waiter !== me.id ? html`<span>${icon('user')}${first(o.waiter)}</span>` : ''}</span>
          <span class="tags"><span class="pill ${{late: 'red', ready: 'green', bill: 'violet', busy: 'blue'}[st.c]}">${st.flag ? icon(st.flag) : ''}${st.l}${st.flag ? html` · ${st.t}′` : ''}</span>${cart ? html`<span class="pill amber">${icon('alert')}Sin enviar</span>` : ''}${held ? html`<span class="pill">Tiempo por marchar</span>` : ''}${later ? html`<span class="pill violet">${later} para después</span>` : ''}${[[false, 'red', 'anulado'], [true, 'amber', 'devuelto']].map(([back, tone, name]) => { const n = o.voided.reduce((t, l) => t + (l.returned === back ? l.qty : 0), 0); return n ? html`<span class="pill ${tone}">${plural(n, name)}</span>` : ''; })}${o.customer?.allergies ? html`<span class="pill red">Alergia</span>` : ''}</span></span></button>
      ${can('floor') && ready.length || o.call && !o.requests.length ? html`<footer>${o.call && !o.requests.length ? html`<button class="btn sm grow" data-do="attend" data-id="${o.id}">${icon('bell')}Llamado atendido</button>` : ''}${can('floor') && ready.length ? html`<button class="btn go sm grow" data-do="serve" data-ids="${ready.join()}">${icon('check')}Entregar ${ready.length === 1 ? 'lo listo' : `los ${ready.length} listos`}</button>` : ''}</footer>` : ''}</article>`;
  }
  const tile = ({t, st}) => html`<button class="mtile t-${st.c}" data-key="m${t.id}" data-do="open" data-id="${t.id}" aria-label="Mesa ${t.number}, ${st.l}"><b>${t.number}</b><span class="cut">${cartCount('t' + t.id) ? 'Sin enviar' : st.c === 'free' ? plural(t.seats, 'puesto') : st.l}</span></button>`;
  const block = (title, list, cls, draw_) => list.length ? html`<section data-key="b${title}"><h3>${title}<span class="pill">${list.length}</span></h3><div class="${cls}">${list.map(draw_)}</div></section>` : '';

  function tables() {
    const s = d.s, words = norm(q).trim(), shut = s.rooms.filter(r => !d.isOpen(r.register)), all = s.tables.filter(t => d.orderOf(t.id) || d.roomOpen(t)).map(t => { const o = d.orderOf(t.id); return {t, o, st: tableState(t, o, d.bookingOf(t.id), d.paidOf(t.id))}; })
      .filter(({t, o}) => (!room || t.room === room) && (!words || norm(`${t.number} ${o?.label || ''} ${o?.customer?.name || ''}`).includes(words)));
    const busy = all.filter(r => r.o && (!mine || r.o.waiter === me.id)).sort((a, b) => a.st.p - b.st.p || (a.o.opened_at < b.o.opened_at ? -1 : 1)), rest = all.filter(r => !r.o);
    return html`${s.tables.length > 12 ? html`<label class="search">${icon('search')}<input class="in" type="search" data-input="q" value="${q}" autocomplete="off" placeholder="Buscar mesa o cliente" aria-label="Buscar mesa o cliente"></label>` : ''}${shut.length ? html`<div class="note amber">${icon('lock')}<span><strong>${shut.map(r => r.name).join(', ')}</strong>: su caja está cerrada y no se puede comandar ahí.</span></div>` : ''}
      ${block('Atender ahora', busy.filter(r => r.st.p <= 1), 'mrows', row)}${block('En servicio', busy.filter(r => r.st.p > 1), 'mrows', row)}
      ${block('Reservadas o por limpiar', rest.filter(r => r.st.c !== 'free'), 'mtiles', tile)}${block('Libres', rest.filter(r => r.st.c === 'free'), 'mtiles', tile)}
      ${busy.length + rest.length ? '' : empty('table', s.tables.length ? 'Nada por aquí' : 'Aún no hay mesas', s.tables.length ? 'No hay mesas con esa búsqueda o filtro.' : 'Un administrador las crea desde un computador, en Salón.')}`;
  }
  function orders(groups) {
    return groups.length ? LANES.map(([k, title]) => block(title, groups.filter(g => g.st === k), 'mrows', g => { const o = d.s.orders.find(x => x.id === g.order); return passCard(g, d.s, o?.table ? html`<button class="btn ${g.n ? '' : 'grow'}" data-do="see" data-id="${o.table}">${icon('list')}Ver mesa</button>` : ''); }))
      : empty('check', 'Todo entregado', 'Lo que envíes a cocina o barra aparecerá aquí.');
  }
  const own = {
    sign: el => signList(el.dataset.id, reload),
    tab: el => { tab = el.dataset.v; root.querySelector('.cmd-b').scrollTop = 0; draw(); }, room: el => { room = +el.dataset.id; draw(); }, q: el => { q = el.value; draw(); },
    mine: () => { mine = !mine; localStorage.cmdMine = mine ? '1' : '0'; draw(); }, phone: phoneAccess, shift: () => myShift(),
    open: el => d.tap(+el.dataset.id), see: el => d.openTable(+el.dataset.id),
    attend: async el => { await post(`orders/${el.dataset.id}/attended`); toast('Llamado atendido'); await reload(); },
  };
  /** Entrega desde la lista. Dentro de una mesa abierta, el botón «Servir» lo maneja su comanda. */
  const serve = async el => {
    const lines = el.dataset.ids.split(',').map(Number);
    for (const l of [...d.tickets, ...d.s.orders].flatMap(x => x.lines)) if (lines.includes(l.id)) l.status = 'served';
    play('dispatched'); draw();
    try { await post('salon/serve', {lines}); toast('Entregado'); } catch (e) { await reload(); throw e; }
  };
  return {
    topics: ['salon', 'kitchen', 'menu'], ticks: true, layout: () => 'flush', load: () => d.load(),
    actions: new Proxy(own, {get: (o, k) => k === 'serve' ? el => el.dataset.ids ? serve(el) : d.panel.actions.serve(el) : o[k] || d.panel?.actions[k]}),
    mounted() { root.onkeydown = e => d.panel?.key(e); addEventListener('popstate', back); },
    stop() { root.onkeydown = null; removeEventListener('popstate', back); },
    render() {
      const s = d.s, groups = passGroups(d.tickets, s.orders, mine), ready = groups.reduce((n, g) => n + g.n, 0), busy = s.tables.filter(t => d.orderOf(t.id)).length;
      return html`<section class="cmd"><div class="cmd-h">${seg([['mesas', html`Mesas <small>${busy}/${s.tables.length}</small>`], ['comandas', html`Comandas${ready ? html` <span class="dot">${ready}</span>` : html` <small>${groups.length}</small>`}`]], tab, 'tab')}
          <div class="chips"><button class="chip ${mine ? 'on' : ''}" data-do="mine" aria-pressed="${mine}">${icon('user')}Mis mesas</button>${can('floor') ? html`<button class="chip" data-do="shift">${icon('star')}Mi turno</button>` : ''}${tab === 'mesas' && s.cash_open && s.rooms.length > 1 ? [{id: 0, name: 'Todas'}, ...s.rooms].map(r => html`<button class="chip ${r.id === room ? 'on' : ''}" data-do="room" data-id="${r.id}">${r.name}</button>`) : ''}<button class="chip hide-m" data-do="phone">${icon('qr')}Abrir en un teléfono</button></div></div>
        <div class="cmd-b">${tab !== 'mesas' ? orders(groups) : s.cash_open ? tables() : closedRoom(s.orders.filter(o => o.table), s.shift)}</div></section>${d.panel ? html`<aside class="panel">${d.panel.render()}</aside>` : ''}`;
    },
  };
};
