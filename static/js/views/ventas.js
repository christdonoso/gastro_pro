import {csv, dates, day, empty, localDay, get, html, icon, money, norm, num, opts, plural, ranges, seg, stat, table, time} from '../core.js';
import {can} from '../app.js';
import {howMuch, whatFor} from './_rebaja.js';
import {STAGES, saleTable, visitSheet, visitTable} from './_venta.js';

const BANDS = [['6-12', 'Mañana (hasta 12 h)'], ['12-16', 'Almuerzo (12 a 16 h)'], ['16-20', 'Tarde (16 a 20 h)'], ['20-30', 'Noche (20 h hasta el cierre)']];
const uniq = l => [...new Map(l.filter(x => x[0]).map(x => [String(x[0]), x])).values()].sort((a, b) => String(a[1]).localeCompare(b[1], 'es'));
const place = r => r.room || r.channel, pays = r => r.methods || r.payments.map(p => ({id: p.id, method: p.method}));

export default ({draw, reload}) => {
  let s, tips, cuts, tab = 'ventas', by = 'mesa', more = false, state = '', range = 'today', from = '', to = '', q = '';
  const f = {method: '', room: '', waiter: '', band: '', register: ''};
  const params = () => from ? {from, to: to || from} : {range};
  const text = r => r.sales ? `${r.label} ${r.name} ${r.waiter} ${r.sales.join(' ')} ${r.clients.map(c => `${c.name} ${c.customer}`).join(' ')}` : `${r.id} ${r.label} ${r.waiter} ${r.who}`;
  const match = r => { const n = new Date(r.at).getHours(), h = n < 6 ? n + 24 : n, [a, b] = f.band ? f.band.split('-') : [0, 30]; return h >= +a && h < +b && (!f.register || r.register === f.register) && (!f.method || pays(r).some(p => p.id === f.method)) && (!f.room || place(r) === f.room) && (!f.waiter || String(r.waiter_id) === f.waiter) && (!q || norm(text(r)).includes(norm(q))); };
  const inState = (r, v = state) => !v || (v === 'void' ? r.state === 'void' || r.voids > 0 : r.state === v);
  const source = () => by === 'mesa' ? s.visits : s.rows, list = () => source().filter(r => match(r) && inState(r));
  const head = () => html`<div class="row wrap between">${seg([['ventas', 'Ventas'], ['propinas', 'Propinas'], ['rebajas', 'Cortesías y descuentos']], tab, 'tab')}<div class="row wrap"><button class="btn" data-do="csv">${icon('down')}Exportar</button>${can('floor') ? html`<a class="btn pri" href="#/mostrador">${icon('cash')}Venta de mostrador</a>` : ''}</div></div><div class="row wrap">${ranges(from ? '' : range)}${dates(from, to)}</div>${s.shift?.since && s.shift.day !== localDay() ? html`<p class="note">${icon('clock')}<span>Estás viendo el <strong>turno del ${day(s.shift.day + 'T12:00')}</strong>, abierto desde las ${time(s.shift.since)}. Incluye lo vendido después de medianoche.</span></p>` : ''}`;

  function tipsView() {
    const net = tips.rows.reduce((n, r) => n + r.net, 0), tip = tips.rows.reduce((n, r) => n + r.tip, 0);
    return html`<div class="page">${head()}<div class="grid" style="--min:200px">${stat('Propinas recaudadas', money(tip), net ? `${num(tip / net * 100)}% de la venta` : 'En el período', 'heart', 'green')}${stat('Por repartir', money(tips.pending), 'De cajas ya cerradas', 'clock', 'amber')}${stat('Ya pagadas', money(tips.paid), 'Al equipo', 'check')}</div><section class="card"><header><h2>Propinas por garzón</h2></header>${tips.rows.length ? table(['Garzón', '#Cobros', '#Personas', '#Venta', '#Propina', '#Total', '#%'], tips.rows.map(r => html`<tr><td class="strong">${r.name}</td><td class="n">${r.count}</td><td class="n">${num(r.guests, 0)}</td><td class="n">${money(r.net)}</td><td class="n">${money(r.tip)}</td><td class="n strong">${money(r.net + r.tip)}</td><td class="n">${num(r.pct)}%</td></tr>`)) : html`<p class="mute">Sin cobros en el período.</p>`}</section></div>`;
  }
  const TONE = {pending: 'amber', applied: 'green', rejected: 'red', granted: 'blue', cancelled: ''};
  function cutsView() {
    const wait = cuts.rows.filter(r => r.status === 'pending').length, top = Object.entries(cuts.rows.filter(r => r.status === 'applied').reduce((m, r) => ({...m, [r.reason]: (m[r.reason] || 0) + r.amount}), {})).sort((a, b) => b[1] - a[1])[0];
    return html`<div class="page">${head()}<div class="grid" style="--min:200px">${stat('Dejado de cobrar', money(cuts.total), plural(cuts.count, 'rebaja aplicada', 'rebajas aplicadas'), 'tag', 'amber')}${stat('Por responder', wait, wait ? 'Aparecen como aviso a quien autoriza' : 'Al día', 'bell', wait ? 'red' : 'green')}${top ? stat('Motivo que más pesa', money(top[1]), top[0], 'chat', 'violet') : ''}</div>
      <section class="card"><header><div><h2>Cortesías y descuentos</h2><span class="small mute">Qué se rebajó, por qué, quién lo pidió y quién lo autorizó</span></div></header>${cuts.rows.length ? table(['Cuenta', 'Rebaja', 'Motivo', 'Pidió', 'Autorizó', 'Estado', '#Monto'], cuts.rows.map(r => html`<tr data-key="r${r.id}"><td><strong class="strong">${r.title}</strong><br><span class="small mute">${day(r.at)} · ${time(r.at)}</span></td><td>${whatFor(r)}<br><span class="small mute">${howMuch(r)}</span></td><td>${r.reason}${r.reply ? html`<br><span class="small mute">Respuesta: ${r.reply}</span>` : ''}</td><td>${r.by || '—'}</td><td>${r.decided_name || '—'}</td><td><span class="pill ${TONE[r.status]}">${r.status_name}</span></td><td class="n strong">${r.amount ? money(r.amount) : '—'}</td></tr>`)) : empty('tag', 'Sin rebajas en estas fechas', 'Se piden desde la cuenta: Opciones → Cortesía o descuento.')}</section></div>`;
  }
  function summary(m) {
    const net = m.net + m.open, got = m.net + m.tips, methods = [...m.methods].sort((a, b) => b.value - a.value);
    return html`<div class="grid" style="--min:185px">${stat('Venta', money(net), m.open ? html`${money(m.net)} cobrado · <strong class="warn">${money(m.open)} por cobrar</strong>` : plural(m.visits, 'cuenta'), 'cash')}${stat('Propina', money(m.tips), m.net ? `${num(m.tips / m.net * 100)}% de lo cobrado` : 'Sin cobros', 'heart', 'green')}${stat('Total', money(net + m.tips), 'Venta más propina', 'calc', 'violet')}${stat('Gasto por persona', money(m.guests ? m.net / m.guests : 0), `${plural(num(m.guests, 0), 'persona')} en ${plural(m.visits, 'cuenta')}`, 'users')}${stat('Descuentos', money(m.discount), 'Cupones y puntos', 'tag', 'amber')}</div>
      ${methods.length ? html`<section class="card"><header><h2>Medios de pago</h2><span class="small mute">${money(got)} recibidos, propina incluida</span></header><div class="methods">${methods.map(x => { const pct = got ? x.value / got * 100 : 0, on = f.method === x.id; return html`<button data-do="method" data-v="${x.id}" class="${on ? 'on' : ''}" aria-pressed="${String(on)}" title="${on ? 'Quitar filtro' : `Ver solo ${x.name}`}"><span class="row between"><span>${x.name}</span><span class="small mute">${num(pct, 0)}%</span></span><b class="num">${money(x.value)}</b><span class="bar"><i style="width:${pct}%"></i></span></button>`; })}</div></section>` : ''}`;
  }
  return {
    topics: ['sales', 'salon', 'prices'], async load() { [s, tips, cuts] = await Promise.all([get('sales', params()), tab === 'propinas' ? get('sales/tips', params()) : null, tab === 'rebajas' ? get('prices/history', params()) : null]); },
    render() {
      if (tab === 'propinas') return tipsView();
      if (tab === 'rebajas') return cutsView();
      const all = source(), rows = list(), found = all.filter(match), shops = uniq(all.map(r => [r.register, r.register])), used = Object.values(f).filter(Boolean).length, some = used || q || state;
      const sel = (k, l, o) => html`<select class="in" data-change="filter" data-f="${k}" aria-label="${l}">${opts(o, f[k], l)}</select>`;
      const states = [['', by === 'mesa' ? 'Todas' : 'Todos'], ...(by === 'mesa' ? [['idle', 'Sin pedir'], ['open', 'Abiertas'], ...[['bill', 'Con precuenta'], ['part', 'Pago parcial']].filter(([v]) => state === v || found.some(r => r.state === v))] : []), ['paid', by === 'mesa' ? 'Pagadas' : 'Válidos'], ['void', by === 'mesa' ? 'Con anulación' : 'Anulados']];
      return html`<div class="page">${head()}${summary(s.summary)}
      <section class="card"><header><div><h2>${by === 'mesa' ? 'Ventas por mesa' : 'Cobros'}</h2><span class="small mute">${by === 'mesa' ? 'Una fila por visita. Ábrela para ver sus cobros y cada cliente' : 'Una fila por pago. Útil para cuadrar comprobantes'}</span></div>${seg([['mesa', 'Por mesa'], ['cobro', 'Por cobro']], by, 'by')}</header>
        <div class="row wrap tools"><label class="search">${icon('search')}<input class="in" type="search" data-input="q" value="${q}" placeholder="Mesa, cliente, garzón o N°" aria-label="Buscar venta"></label><button class="btn ${used ? 'tint' : ''}" data-do="more" aria-expanded="${String(more)}">${icon('gear')}Filtros${used ? ` (${used})` : ''}</button>${some ? html`<button class="btn" data-do="clear">${icon('x')}Limpiar</button>` : ''}</div>
        ${more ? html`<div class="filters">${sel('method', 'Todos los pagos', uniq(all.flatMap(r => pays(r).map(p => [p.id, p.method]))))}${sel('room', 'Todos los salones', uniq(all.map(r => [place(r), place(r)])))}${sel('waiter', 'Todos los garzones', uniq(all.map(r => [r.waiter_id, r.waiter])))}${sel('band', 'Todo el día', BANDS)}${shops.length > 1 ? sel('register', 'Todas las cajas', shops) : ''}</div>` : ''}
        <div class="chips" role="group" aria-label="Estado">${states.map(([v, l]) => html`<button class="chip ${state === v ? 'on' : ''}" data-do="state" data-v="${v}" aria-pressed="${String(state === v)}">${v ? html`<i class="dot-s ${v}"></i>` : ''}${l} <span class="num">${found.filter(r => inState(r, v)).length}</span></button>`)}</div>
        ${rows.length ? (by === 'mesa' ? visitTable : saleTable)(rows) : empty('doc', some ? 'Nada con estos filtros' : 'Sin ventas', some ? 'Prueba con otro estado o limpia los filtros.' : 'No hay ventas en estas fechas.')}${s.limited ? html`<p class="small mute" style="margin-top:12px">Se muestran las 500 cuentas más recientes. Los totales de arriba consideran todo el período; acota las fechas para ver el resto.</p>` : ''}</section></div>`;
    },
    actions: {
      range: el => { range = el.dataset.v; from = to = ''; return reload(); }, from: el => { from = el.value; if (!to || to < from) to = from; return reload(); }, to: el => { to = el.value; if (!from || from > to) from = to; return reload(); },
      tab: async el => { tab = el.dataset.v; await reload(); }, by: el => { by = el.dataset.v; if (by === 'cobro' && ['idle', 'open', 'bill', 'part'].includes(state)) state = ''; draw(); }, state: el => { state = el.dataset.v; draw(); }, more: () => { more = !more; draw(); },
      method: el => { f.method = f.method === el.dataset.v ? '' : el.dataset.v; draw(); }, filter: el => { f[el.dataset.f] = el.value; draw(); }, clear: () => { for (const k in f) f[k] = ''; q = state = ''; draw(); }, q: el => { q = el.value; draw(); },
      visit: el => { visitSheet(s.visits.find(v => v.id === +el.dataset.id), s.rows, {focus: +el.dataset.sale, reload}); },
      csv: () => { const at = d => new Date(d).toLocaleString('es-CL');
        if (tab === 'propinas') return csv('propinas', [['Garzón', 'Cobros', 'Personas', 'Venta', 'Propina', 'Total', '%'], ...tips.rows.map(r => [r.name, r.count, r.guests, r.net, r.tip, r.net + r.tip, r.pct])]);
        if (tab === 'rebajas') return csv('cortesias-y-descuentos', [['Fecha', 'Cuenta', 'Qué', 'Rebaja', 'Motivo', 'Pidió', 'Autorizó', 'Respuesta', 'Estado', 'Monto'], ...cuts.rows.map(r => [at(r.at), r.title, whatFor(r), howMuch(r), r.reason, r.by, r.decided_name, r.reply, r.status_name, r.amount])]);
        if (by === 'mesa') return csv('ventas-por-mesa', [['Cuenta', 'Apertura', 'Último cobro', 'Mesa', 'Salón', 'Canal', 'Garzón', 'Personas', 'Cobros', 'Venta', 'Propina', 'Total', 'Por cobrar', 'Descuento incluido', 'Pago', 'Caja', 'Estado'], ...list().map(v => [v.id, at(v.opened_at), v.sales.length ? at(v.at) : '', v.label, v.room, v.channel, v.waiter, v.guests, v.sales.length, v.net, v.tip, v.total, v.due, v.discount, v.methods.map(m => m.method).join(' + '), v.register, STAGES[v.state][0]])]);
        csv('cobros', [['Cobro', 'Cuenta', 'Fecha', 'Origen', 'Cliente', 'Salón', 'Canal', 'Garzón', 'Venta', 'Propina', 'Total', 'Descuento incluido', 'Pago', 'Caja', 'Estado'], ...list().map(r => [r.id, r.visit, at(r.at), r.label, r.who, r.room, r.channel, r.waiter, r.net, r.tip, r.total, r.discount, r.payments.map(p => `${p.method} ${p.amount}`).join(' + '), r.register, r.voided ? 'Anulada' : 'Válida'])]); },
    },
  };
};
