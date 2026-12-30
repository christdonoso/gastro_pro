import {amount, bars, day, empty, get, html, icon, localDay, money, num, plural, stat, time} from '../core.js';
import {can, me, navigate} from '../app.js';

export default () => {
  let s;
  const delta = (a, b) => !a && b ? `Hace una semana a esta hora: ${money(b)}` : b ? `${a >= b ? '+' : ''}${num((a / b - 1) * 100, 0)}% que hace una semana a esta hora` : 'Sin ventas comparables aún';
  const lists = () => s.cash_open ? [] : s.checklists.filter(c => !c.done && c.moment === 'open');
  const todo = () => [
    s.long && can('cash') && ['clock', 'amber', `El turno lleva ${s.long} horas abierto`, 'Ciérralo cuando termine la atención.', 'caja'],
    ...lists().map(c => ['list', 'amber', c.name, 'Falta para poder abrir el local.', 'equipo']),
    !s.cash_open && can('cash') && !lists().length && ['cash', 'amber', 'La caja y el salón están cerrados', 'Abre la caja para poder comandar y cobrar.', 'caja'],
    s.late && ['clock', 'red', plural(s.late, 'plato atrasado', 'platos atrasados'), 'Superaron su tiempo de cocción.', 'cocina'],
    s.bad_reviews && ['star', 'red', plural(s.bad_reviews, 'mala experiencia', 'malas experiencias') + ' sin atender', 'Contáctalos antes de que lo publiquen.', 'clientes'],
    s.low?.length && can('purchasing') && ['truck', 'amber', plural(s.low.length, 'insumo') + ' bajo el mínimo', s.low.slice(0, 3).map(i => i.name).join(', '), 'compras'],
    s.expiring?.length && ['alert', 'amber', plural(s.expiring.length, 'lote') + ' por vencer', s.expiring.slice(0, 3).map(i => `${i.name} (${amount(i.qty, i.unit)})`).join(', '), 'bodega'],
    s.bills?.count && ['doc', '', `${money(s.bills.total)} por pagar en 7 días`, plural(s.bills.count, 'vencimiento'), 'finanzas'],
  ].filter(Boolean);
  return {
    topics: ['salon', 'kitchen', 'sales', 'stock', 'crm', 'team'],
    async load() { s = await get('home'); },
    render() {
      const list = todo(), hours = s.hours?.map((_, i) => { const h = (i + s.first_hour) % 24; return {label: `${h}:00`, short: h, value: s.hours[h]}; }), first = hours?.findIndex(h => h.value), last = hours?.findLastIndex(h => h.value);
      return html`<div class="page"><div class="row wrap between"><div><h1>Hola, ${me.name.split(' ')[0]}</h1><span class="mute">${day(new Date())} · ${s.tables ? `${s.busy} de ${s.tables} mesas ocupadas` : 'Salón sin mesas creadas'}</span></div><div class="row wrap">${!s.cash_open ? can('cash') ? html`<button class="btn pri" data-do="go" data-id="caja">${icon('cash')}Abrir caja y salón</button>` : html`<span class="pill amber">${icon('lock')}Salón cerrado</span>` : can('floor') ? html`<button class="btn pri" data-do="go" data-id="salon">${icon('plus')}Nueva comanda</button>` : ''}</div></div>
      <div class="grid" style="--min:210px">${s.today ? html`${stat(localDay() === s.day ? 'Venta de hoy' : `Venta del turno del ${day(s.day + 'T12:00')}`, money(s.today.sales + s.today.open), html`${money(s.today.sales)} cobrado · <strong class="warn">${money(s.today.open)} por cobrar</strong><br>Cobrado: ${delta(s.today.sales, s.last_week.sales)}`, 'cash')}${stat('Gasto por persona', money(s.today.guests ? s.today.sales / s.today.guests : 0), `${num(s.today.guests, 0)} personas atendidas`, 'user', 'violet')}` : ''}${stat('En el salón ahora', s.guests, plural(s.orders_live, 'cuenta abierta', 'cuentas abiertas'), 'table', 'green')}${stat('En cocina', s.cooking, s.late ? html`<span class="bad strong">${s.late} con atraso</span>` : 'Todo a tiempo', 'pot', s.late ? 'red' : 'amber')}</div>
      <div class="grid" style="align-items:start"><section class="card"><header><h2>Requiere tu atención</h2>${list.length ? html`<span class="pill">${list.length}</span>` : ''}</header>${list.length ? html`<div class="stack" style="gap:9px">${list.map(([ic, tone, t, sub, id]) => html`<button class="note ${tone}" style="text-align:left;width:100%;align-items:center" data-do="go" data-id="${id}">${icon(ic)}<span class="grow"><strong>${t}</strong><br>${sub}</span>${icon('next')}</button>`)}</div>` : empty('check', 'Todo en orden', 'No hay nada urgente por resolver.')}</section>
      ${hours ? html`<section class="card"><header><h2>Venta por hora</h2>${s.rating?.n ? html`<span class="pill amber">${icon('star')}${num(s.rating.avg)} en ${plural(s.rating.n, 'encuesta')}</span>` : ''}</header>${first >= 0 ? bars(hours.slice(Math.max(0, first - 1), last + 2), 'Venta por hora') : empty('chart', 'Aún no hay ventas hoy', 'El gráfico se arma solo con cada comanda.')}</section>` : ''}
      <section class="card"><header><h2>Próximas reservas</h2></header>${s.bookings.length ? html`<div class="list">${s.bookings.map(b => html`<div><strong class="strong num">${time(b.at)}</strong><span class="grow">${b.name}</span><span class="pill ${b.arrived ? 'green' : ''}">${b.arrived ? `Llegaron ${b.arrived} de ${b.party}` : `${b.party} pers.`}</span><span class="small mute">${b.table ? `Mesa ${b.table}` : 'Sin mesa'}</span></div>`)}</div>` : html`<p class="mute">No quedan reservas para hoy.</p>`}</section>
      ${s.sold_out.length ? html`<section class="card"><header><h2>Agotados en carta</h2></header><div class="row wrap">${s.sold_out.map(n => html`<span class="pill red">${n}</span>`)}</div></section>` : ''}</div></div>`;
    },
    actions: {go: el => navigate(el.dataset.id)},
  };
};
