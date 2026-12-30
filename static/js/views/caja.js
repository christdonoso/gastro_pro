import {dates, day, formSheet, get, hbars, html, icon, mins, money, plural, post, ranges, sheet, table, time, toast} from '../core.js';
import {can, navigate} from '../app.js';
import {listStatus, runSheet, signList} from './_listas.js';
import {triple, visitSheet, visitTable} from './_venta.js';

const BILLS = [20000, 10000, 5000, 2000, 1000, 500, 100, 50, 10];
const review = can('void', 'finance');
const gap = d => html`<span class="pill ${!d ? 'green' : d < 0 ? 'red' : 'amber'}">${d ? (d > 0 ? '+' : '−') + money(Math.abs(d)) : 'Cuadra'}</span>`;
const span = m => m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60 ? `${m % 60} min` : ''}`;
const shift = h => `${time(h.opened_at)} a ${day(h.opened_at) === day(h.closed_at) ? '' : day(h.closed_at) + ', '}${time(h.closed_at)}`;
const moveList = list => html`<div class="list">${list.map(m => html`<div><span class="grow"><strong class="strong">${m.note}</strong><br><span class="small mute">${m.kind} · ${time(m.at)}${m.by ? ` · ${m.by}` : ''}</span></span><strong class="num ${m.out ? 'bad' : 'ok'}">${m.out ? '−' : '+'}${money(m.amount)}</strong></div>`)}</div>`;
/** Paso numerado para abrir o cerrar la caja. */
const step = (n, done, title, hint, body = '') => html`<li class="${done ? 'done' : ''}"><i>${done ? icon('check') : n}</i><div class="stack" style="gap:8px"><span><strong class="strong">${title}</strong><br><span class="small mute">${hint}</span></span>${body}</div></li>`;
const row = (l, v, cls = '') => html`<div class="row between ${cls}"><span>${l}</span><span class="num strong">${v}</span></div>`;
export default ({draw, reload}) => {
  let s, long = 0, lists = [], range = '30d', from = '', to = '';
  const params = () => from ? {from, to: to || from} : {range};
  const many = () => s.registers.length > 1, reg = id => s.registers.find(r => r.id === +id);
  const run = async (data, text) => { await post('cash', data); await reload(); toast(text); };
  const pending = m => lists.filter(l => l.moment === m && !l.done), openCount = () => s.registers.filter(r => r.session).length;
  function close(r) {
    const count = {}; let note = '';
    const total = () => BILLS.reduce((t, b) => t + b * (count[b] || 0), 0);
    sheet({title: many() ? `Cerrar ${r.name}` : 'Cierre con arqueo ciego', sub: 'Cuenta todo el efectivo del cajón, incluido el fondo inicial. El resultado se compara después de confirmar.',
      body: () => html`<div class="bills">${BILLS.map(b => html`<label><span class="strong num">${money(b)}</span><input class="in" inputmode="numeric" data-input="n" data-b="${b}" value="${count[b] || ''}" placeholder="0" aria-label="Cantidad de ${money(b)}"><span class="num ${count[b] ? 'strong' : 'mute'}">${money(b * (count[b] || 0))}</span></label>`)}</div><div class="sum"><div><strong class="strong">Total contado</strong><strong class="big num">${money(total())}</strong></div></div><label class="field"><span>Observación</span><input class="in" data-input="note" value="${note}" maxlength="200"></label>`,
      foot: html`<button class="btn" data-do="_close">Volver</button><button class="btn dark" data-do="ok">Cerrar caja</button>`,
      actions: x => ({n: el => { count[el.dataset.b] = +el.value.replace(/\D/g, ''); x.draw(); }, note: el => { note = el.value; }, ok: async () => { await run({action: 'close', register: r.id, counted: total(), note}, many() ? `${r.name} cerrada` : 'Caja y salón cerrados'); x.close(); }})});
  }
  function card(r) {
    const c = r.session, moment = c ? 'close' : 'open', needed = !c || openCount() === 1, all = needed ? lists.filter(l => l.moment === moment) : [], todo = all.filter(l => !l.done);
    const name = many() ? r.name : 'Caja', where = many() && r.rooms.length ? `Atiende ${r.rooms.join(', ')}` : '', signed = `${all.length - todo.length} de ${all.length} firmadas`;
    if (!c) return html`<section class="card stack till" data-key="r${r.id}"><header><i class="tile off">${icon('lock')}</i><div class="grow"><h2>${name} cerrada</h2><span class="small mute">${where || 'Ábrela para empezar a comandar y cobrar'}</span></div><span class="pill">Cerrada</span></header>
      <ol class="steps">${all.length ? step(1, !todo.length, 'Firmar las listas de apertura', signed, todo.length ? listStatus(all, 'open') : '') : ''}${step(all.length ? 2 : 1, false, 'Contar el fondo inicial', 'El efectivo con el que parte el cajón', html`<button class="btn pri lg" data-do="open" data-r="${r.id}" ${todo.length ? html`disabled` : ''}>${icon('cash')}Abrir ${many() ? r.name : 'caja'}</button>`)}</ol></section>`;
    const due = c.live.reduce((n, o) => n + o.due, 0), late = c.undelivered, blocked = c.live.length || late.length || todo.length;
    return html`<section class="card stack till" data-key="r${r.id}"><header><i class="tile">${icon('cash')}</i><div class="grow"><h2>${name} abierta</h2><span class="small mute">${[`Turno del ${day(c.day + 'T12:00')}, desde las ${time(c.opened_at)}`, c.by, `fondo ${money(c.opening)}`, where].filter(Boolean).join(' · ')}</span></div><span class="pill green">${icon('clock')}${span(mins(c.opened_at))}</span></header>
      ${long ? html`<div class="note amber">${icon('clock')}<span><strong>El turno lleva ${long} horas abierto.</strong> Puedes seguir atendiendo; ciérralo cuando corresponda.</span></div>` : ''}
      ${c.sold ? html`<div class="stack" style="gap:8px"><div class="row between"><h3>Cobrado en este turno</h3><a class="small strong" href="#/ventas">Ver ventas</a></div>${triple(c.sold.net, c.sold.tip, c.sold.total, due)}<span class="small mute">${plural(c.visits, 'cuenta')} en ${plural(c.sales, 'cobro')}${c.refunded.count ? ` · ${plural(c.refunded.count, 'devolución', 'devoluciones')} por ${money(c.refunded.total)}, sin contar en el total` : ''}</span></div>` : html`<div class="row between wrap"><span>${plural(c.visits, 'cuenta')} en ${plural(c.sales, 'cobro')}${due ? html` · <strong class="warn">${money(due)} por cobrar</strong>` : ''}</span><a class="small strong" href="#/ventas">Ver ventas</a></div>`}
      <div class="grid" style="--min:310px;align-items:start;gap:20px">
        <div class="stack"><h3>Para cerrar la caja</h3><ol class="steps">
          ${step(1, !c.live.length, 'Cobrar las cuentas abiertas', c.live.length ? `${plural(c.live.length, 'cuenta')} por ${money(due)}` : 'No queda ninguna', c.live.length ? html`<div class="list">${c.live.map(o => html`<div data-key="l${o.id}"><span class="grow"><strong class="strong">${o.title}</strong>${o.name ? ` · ${o.name}` : ''}${o.waiter ? html`<br><span class="small mute">Atiende ${o.waiter}</span>` : ''}</span><strong class="num strong">${o.due ? money(o.due) : 'Sin consumo'}</strong></div>`)}</div><button class="btn sm tint" data-do="floor" data-id="${c.live.some(o => o.table) ? 'salon' : 'mostrador'}">${icon('table')}Ir a cobrarlas o liberarlas</button>` : '')}
          ${step(2, !late.length, 'Entregar los pedidos pagados', late.length ? `${plural(late.length, 'pedido')} sin marcar como ${late.length === 1 ? 'entregado' : 'entregados'}` : 'No queda ninguno', late.length ? html`<div class="list">${late.map(o => html`<div data-key="u${o.id}"><span class="grow"><strong class="strong">${o.title}</strong>${o.name ? ` · ${o.name}` : ''} <span class="small mute">pagado ${day(o.closed_at)}, ${time(o.closed_at)}</span><br><span class="small mute">${o.lines.map(l => `${l.qty} × ${l.name} (${l.state.toLowerCase()})`).join(', ')}</span></span><button class="btn sm tint" data-do="settle" data-r="${r.id}" data-id="${o.id}">${icon('check')}Entregado</button></div>`)}</div>` : '')}
          ${all.length ? step(3, !todo.length, 'Firmar las listas de cierre', signed, todo.length ? listStatus(all, 'close') : '') : ''}
          ${step(all.length ? 4 : 3, false, 'Contar el efectivo', blocked ? 'Se habilita al completar los pasos anteriores' : 'El resultado se compara después de confirmar', html`<button class="btn dark" data-do="close" data-r="${r.id}" ${blocked ? html`disabled` : ''}>${icon(blocked ? 'lock' : 'cash')}Contar y cerrar</button>`)}</ol></div>
        <div class="stack"><h3>Movimientos de efectivo</h3><div class="trio"><button class="btn sm" data-do="move" data-r="${r.id}" data-k="in">${icon('plus')}Ingreso</button><button class="btn sm" data-do="move" data-r="${r.id}" data-k="withdraw">${icon('out')}Retiro</button><button class="btn sm" data-do="move" data-r="${r.id}" data-k="petty">${icon('minus')}Caja chica</button></div>${c.moves.length ? moveList(c.moves) : html`<p class="small mute">Sin movimientos. Registra aquí todo efectivo que entre o salga sin ser una venta.</p>`}</div></div></section>`;
  }
  async function detail(id) {
    const d = await get(`cash/${id}`), h = s.history.find(x => x.id === id);
    const x = sheet({title: many() ? d.register : 'Turno de caja', ic: 'cash', wide: true, tag: review ? gap(d.difference) : '', sub: `${day(d.opened_at)}, ${shift(d)}`,
      body: html`${review ? html`${triple(d.net, d.tip_total, d.net + d.tip_total)}` : ''}<div class="grid" style="--min:230px;align-items:start"><section class="card stack" style="gap:8px"><h3>Apertura</h3>${row('Abrió', d.opened_by || '—')}${row('Fondo inicial', money(d.opening))}</section>
          <section class="card stack" style="gap:8px"><h3>Cierre</h3>${row('Cerró', d.by || '—')}${row('Efectivo contado', money(d.counted))}${review ? html`${row('Efectivo esperado', money(d.expected))}<div class="row between"><span>Diferencia</span>${gap(d.difference)}</div>` : ''}</section></div>
        ${d.note ? html`<p class="note">${icon('chat')}${d.note}</p>` : ''}
        <section class="card stack" style="gap:8px"><h3>Listas firmadas</h3>${d.lists.length ? html`<div class="list">${d.lists.map(r => html`<div><button class="grow" style="text-align:left;min-height:40px" data-do="run" data-id="${r.id}"><strong class="strong">${r.name}</strong><br><span class="small mute">${r.moment_name} · ${r.by} a las ${time(r.at)}</span></button>${r.alerts ? html`<span class="pill red">${plural(r.alerts, 'alerta')}</span>` : html`<span class="pill green">Conforme</span>`}<button class="btn sm" data-do="run" data-id="${r.id}">Ver</button></div>`)}</div>` : html`<p class="mute">No se firmaron listas ese día.</p>`}</section>
        <section class="card stack" style="gap:8px"><h3>${review ? 'Medios de pago' : 'Ventas del turno'}</h3>${d.methods.length ? hbars(d.methods) : ''}${row('Cobros', d.count)}${review ? '' : row('Propinas', money(d.tip_total))}${d.discount ? row('Descuentos', money(d.discount)) : ''}${d.voided ? row('Cobros anulados', d.voided, 'bad') : ''}${d.refunded.count ? row(`Devoluciones (${d.refunded.count}), sin contar en el total`, money(d.refunded.total), 'bad') : ''}</section>
        ${d.visits.length ? html`<section class="card"><header><h3>Ventas por mesa</h3></header>${visitTable(d.visits)}</section>` : ''}
        ${d.moves.length ? html`<section class="card stack" style="gap:8px"><h3>Movimientos de efectivo</h3>${moveList(d.moves)}</section>` : ''}`,
      foot: html`${h?.tips.length ? html`<button class="btn" data-do="tips">${icon('heart')}Propinas del turno</button>` : ''}<button class="btn pri" data-do="_close">Listo</button>`,
      actions: {visit: el => visitSheet(d.visits.find(v => v.id === +el.dataset.id), d.rows), run: el => runSheet(d.lists.find(r => r.id === +el.dataset.id)), tips: () => { x.close(); payTips(h); }}});
  }
  function payTips(h) {
    const x = sheet({title: 'Reparto de propinas', sub: `Cierre del ${day(h.closed_at)}`, body: () => html`<div class="list">${h.tips.map(t => html`<div><span class="grow"><strong class="strong">${t.name}</strong><br><span class="small mute">${t.pool}${t.bonus ? ` · bono de venta ${money(t.bonus)}` : ''}</span></span><strong class="num strong">${money(t.amount + t.bonus)}</strong><button class="btn sm ${t.paid ? 'go' : ''}" data-do="paid" data-id="${t.id}">${t.paid ? html`${icon('check')}Pagado` : 'Marcar pagado'}</button></div>`)}</div>`, actions: {paid: async e => { await post(`tips/${e.dataset.id}/pay`); const t = h.tips.find(v => v.id === +e.dataset.id); t.paid = !t.paid; x.draw(); }}});
  }
  return {
    topics: ['sales', 'salon', 'team', 'kitchen'],
    async load() { const [a, b] = await Promise.all([get('cash', params()), get('team/checklists')]); s = a; lists = b.rows.filter(c => c.required); long = b.long; },
    render: () => html`<div class="page">${can('admin') ? html`<div class="row wrap between"><span class="mute">${many() ? `${s.registers.filter(r => r.session).length} de ${s.registers.length} cajas abiertas` : ''}</span><button class="btn sm" data-do="setup">${icon('gear')}Administrar cajas</button></div>` : ''}
        ${many() ? html`<div class="grid" style="--min:min(100%,400px);align-items:start">${s.registers.map(card)}</div>` : card(s.registers[0])}
        <section class="card"><header><div><h2>Turnos cerrados</h2><span class="small mute">Cada turno queda en el día en que se abrió, aunque termine después de medianoche</span></div></header><div class="row wrap" style="margin-bottom:12px">${ranges(from ? '' : range)}${dates(from, to)}</div>${s.history.length ? table(['Turno', 'Cerró', ...(review ? ['#Venta', '#Propina', '#Total'] : ['#Propinas']), '#Contado', ...(review ? ['#Diferencia'] : [])], s.history.map(h => html`<tr data-do="detail" data-id="${h.id}" data-key="h${h.id}"><td><button type="button" class="rowname">${day(h.opened_at)}</button><span class="small mute">${many() ? `${h.register} · ` : ''}${shift(h)}</span></td><td>${h.by || '—'}${h.tips.some(p => !p.paid) ? html`<br><span class="small warn">Propinas por pagar</span>` : ''}</td>${review ? html`<td class="n">${money(h.sold.net)}</td><td class="n">${money(h.sold.tip)}</td><td class="n strong">${money(h.sold.total)}</td>` : html`<td class="n">${money(h.tips.reduce((n, p) => n + p.amount + p.bonus, 0))}</td>`}<td class="n">${money(h.counted)}</td>${review ? html`<td class="n">${gap(h.difference)}</td>` : ''}</tr>`)) : html`<p class="mute">No hay cierres en estas fechas.</p>`}</section></div>`,
    actions: {
      sign: el => signList(el.dataset.id, reload), setup: () => navigate('ajustes/cajas'), floor: el => navigate(el.dataset.id), detail: el => detail(+el.dataset.id),
      range: el => { range = el.dataset.v; from = to = ''; return reload(); }, from: el => { from = el.value; if (!to || to < from) to = from; return reload(); }, to: el => { to = el.value; if (!from || from > to) from = to; return reload(); },
      open: el => { const r = reg(el.dataset.r); return formSheet({title: many() ? `Abrir ${r.name}` : 'Abrir caja', ic: 'cash', label: 'Abrir caja', fields: [{name: 'opening', label: 'Fondo inicial en efectivo', type: 'money', required: true, place: '50000'}], save: d => run({action: 'open', register: r.id, ...d}, `${many() ? r.name : 'Caja'} abierta: ya se puede comandar`)}); },
      move: el => formSheet({title: {petty: 'Gasto de caja chica', withdraw: 'Retiro de efectivo', in: 'Ingreso de efectivo'}[el.dataset.k], fields: [{name: 'amount', label: 'Monto', type: 'money', required: true}, {name: 'note', label: 'Motivo', required: true}], save: d => run({action: 'move', register: +el.dataset.r, kind: el.dataset.k, ...d}, 'Movimiento registrado')}),
      settle: el => {
        const r = reg(el.dataset.r), o = r.session.undelivered.find(x => x.id === +el.dataset.id);
        sheet({title: `¿Se entregó ${o.title}?`, ic: 'check', sub: 'Confírmalo solo si el cliente recibió todo. Saldrá de cocina, barra y retiro.', body: html`<div class="list">${o.lines.map(l => html`<div><b class="num">${l.qty}</b><span class="grow strong">${l.name}</span><span class="pill">${l.state}</span></div>`)}</div>`,
          foot: html`<button class="btn" data-do="_close">Volver</button><button class="btn go" data-do="ok">Sí, se entregó</button>`, actions: x => ({ok: async () => { await run({action: 'settle', register: r.id, order: o.id}, `${o.title}: entregado`); x.close(); }})});
      },
      close: el => close(reg(el.dataset.r)),
    },
  };
};
