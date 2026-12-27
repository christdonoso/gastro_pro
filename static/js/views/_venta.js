// La venta de una mesa: tabla con Venta, Propina y Total, y ficha con sus cobros, clientes y productos.
import {day, formSheet, html, icon, localDay, money, num, plural, post, raw, seg, sheet, time, toast} from '../core.js';
import {can, navigate} from '../app.js';

const when = d => (localDay(new Date(d)) === localDay() ? '' : `${day(d)}, `) + time(d);
const sum = (list, k) => list.reduce((n, x) => n + x[k], 0);
export const triple = (net, tip, total, extra) => html`<dl class="triple"><div><dt>Venta</dt><dd class="num">${money(net)}</dd></div><div><dt>Propina</dt><dd class="num">${money(tip)}</dd></div><div><dt>Total</dt><dd class="num">${money(total)}</dd></div>${extra ? html`<div class="due"><dt>Por cobrar</dt><dd class="num">${money(extra)}</dd></div>` : ''}</dl>`;
const status = v => v.state === 'open' ? html`<span class="pill amber">Abierta</span>` : v.state === 'void' ? html`<span class="pill red">Anulada</span>` : v.voids ? html`<span class="pill red">${plural(v.voids, 'cobro anulado', 'cobros anulados')}</span>` : '';

function ledger(first, rows, total, foot) {
  return html`<div class="tw"><table class="ledger"><thead><tr><th>${first}</th><th class="hide-m">Garzón</th><th class="hide-m">Hora</th><th class="hide-m">Pago</th><th class="n">Venta</th><th class="n">Propina</th><th class="n">Total</th></tr></thead><tbody>${rows}</tbody><tfoot><tr><th scope="row">${foot}</th><td class="hide-m" colspan="3"></td><td class="n">${money(sum(total, 'net'))}</td><td class="n">${money(sum(total, 'tip'))}</td><td class="n">${money(sum(total, 'total'))}</td></tr></tfoot></table></div>`;
}
const cells = (v, name, sub, pay) => html`<td><button type="button" class="rowname">${name}</button><span class="small mute">${sub}<span class="only-m"> · ${when(v.at)}</span></span>${v.due ? html`<span class="only-m small warn"><br>Faltan ${money(v.due)}</span>` : ''}</td><td class="hide-m">${v.waiter || '—'}</td><td class="hide-m num">${when(v.at)}</td><td class="hide-m">${pay}</td>`;

/** Una fila por mesa o pedido. La acción `visit` abre su ficha. */
export const visitTable = list => ledger('Mesa', list.map(v => html`<tr data-do="visit" data-id="${v.id}" data-key="v${v.id}" class="${v.state}">${cells(v, html`${v.label} ${status(v)}`, [v.room || v.channel, v.sales.length > 1 ? plural(v.sales.length, 'cobro') : v.name].filter(Boolean).join(' · '), v.methods.map(m => m.method).join(' + ') || '—')}<td class="n">${money(v.net)}</td><td class="n">${money(v.tip)}</td><td class="n"><strong class="strong">${money(v.total)}</strong>${v.due ? html`<span class="hide-m small warn"><br>Faltan ${money(v.due)}</span>` : ''}</td></tr>`), list, plural(list.length, 'cuenta'));
/** Una fila por cobro, para cuadrar comprobantes. */
export const saleTable = list => { const ok = list.filter(r => !r.voided);
  return ledger('Cobro', list.map(r => html`<tr data-do="visit" data-id="${r.visit}" data-sale="${r.id}" data-key="s${r.id}" class="${r.state}">${cells(r, html`${r.label}${r.voided ? html` <span class="pill red">Anulado</span>` : ''}`, [`N° ${r.id}`, r.who || r.room || r.channel].join(' · '), r.payments.map(p => p.method).join(' + '))}<td class="n">${money(r.net)}</td><td class="n">${money(r.tip)}</td><td class="n"><strong class="strong">${money(r.total)}</strong></td></tr>`), ok, plural(ok.length, 'cobro válido', 'cobros válidos')); };

const goods = list => html`<div class="goods">${list.map(l => html`<div><b class="num">${num(l.qty, 2)}</b><span class="grow">${l.name}</span><span class="num">${money(l.amount)}</span></div>`)}</div>`;
const off = n => n ? html`<div class="row between ok"><span>Descuento (cupón o puntos)</span><span class="num">−${money(n)}</span></div>` : '';
const fold = (key, open, head, right, body) => html`<details class="slip" data-key="${key}" ${open ? raw('open') : ''}><summary>${head}<span class="right"><strong class="strong num">${right[0]}</strong><br><span class="small ${right[2] || 'mute'}">${right[1]}</span></span>${icon('chev')}</summary><div class="stack">${body}</div></details>`;

/** Ficha de la mesa. `rows` son los cobros cargados; `focus` abre uno en particular. */
export function visitSheet(v, rows, {focus, reload} = {}) {
  const sales = v.sales.map(id => rows.find(r => r.id === id)).filter(Boolean), split = v.clients.length > 1;
  let tab = 'cobros';
  const products = () => { const all = new Map(); for (const l of v.clients.flatMap(c => c.lines)) { const x = all.get(l.name) || {name: l.name, qty: 0, amount: 0}; x.qty += +l.qty; x.amount += l.amount; all.set(l.name, x); } return [...all.values()].sort((a, b) => b.amount - a.amount); };
  const views = {
    cobros: () => html`${sales.map((r, n) => fold(`c${r.id}`, focus ? r.id === focus : sales.length === 1, html`<i class="ord-n">${n + 1}</i><span class="grow"><strong class="strong">${r.who || (sales.length > 1 ? `Cobro ${n + 1}` : 'Cuenta completa')}</strong>${r.voided ? html` <span class="pill red">Anulado</span>` : ''}<br><span class="small mute">${time(r.at)} · ${r.payments.map(p => p.method).join(' + ')}</span></span>`, [money(r.total), r.tip ? `incluye ${money(r.tip)} de propina` : 'sin propina'],
        html`${r.voided ? html`<p class="note red">${icon('alert')}Anulado: ${r.void_reason}</p>` : ''}${goods(r.lines)}${off(r.discount)}${triple(r.net, r.tip, r.total)}${r.payments.length > 1 ? r.payments.map(p => html`<div class="row between"><span>${p.method}</span><span class="num">${money(p.amount)}</span></div>`) : ''}
          <div class="row wrap"><span class="small mute grow">Cobro N° ${r.id} · ${r.register}</span><a class="btn sm" href="/api/sales/${r.id}/ticket.pdf" target="_blank" rel="noopener">${icon('print')}Reimprimir</a>${!r.voided && can('cash') && can('void') && r.can_void ? html`<button type="button" class="btn sm red" data-do="void" data-id="${r.id}">Anular cobro</button>` : ''}</div>`))}
      ${v.due ? html`<div class="note amber">${icon('clock')}<span class="grow"><strong>Faltan ${money(v.due)} por cobrar</strong><br>${sales.length ? 'La mesa sigue abierta y ya tiene pagos parciales.' : 'La mesa sigue abierta. Lo comandado ya suma en la venta.'}</span></div>` : ''}`,
    clientes: () => html`${v.clients.map(c => fold(`p${c.seat}`, false, html`<i class="ord-n">${c.seat ? c.name[0].toUpperCase() : icon('users')}</i><span class="grow"><strong class="strong">${c.name}</strong><br><span class="small mute">${c.customer && c.customer !== c.name ? `${c.customer} · ` : ''}${plural(c.lines.length, 'producto')}</span></span>`, [money(c.total), c.due ? `faltan ${money(c.due)}` : 'pagado', c.due ? 'warn' : 'ok'], html`${goods(c.lines)}${off(c.discount)}${triple(c.net, c.tip, c.total, c.due)}`))}<p class="small mute">Si un cobro incluyó a varias personas, su propina y descuento se reparten según lo que consumió cada una.</p>`,
    productos: () => html`${goods(products())}${off(v.discount)}`,
  };
  const x = sheet({title: v.label, ic: v.room ? 'table' : 'bag', tag: status(v), sub: [v.room || v.channel, v.name, plural(v.guests, 'persona'), v.waiter && `atiende ${v.waiter}`, `${when(v.opened_at)}${v.state === 'open' ? '' : ` a ${time(v.at)}`}`].filter(Boolean).join(' · '),
    body: () => html`${triple(v.net, v.tip, v.total, v.due)}${seg([['cobros', `Cobros (${sales.length})`], ...(split ? [['clientes', `Por cliente (${v.clients.length})`]] : []), ...(v.clients.length ? [['productos', 'Productos']] : [])], tab, 'tab')}<div class="stack" data-key="t-${tab}" style="gap:9px">${views[tab]()}</div>`,
    foot: html`${sales.length ? html`<a class="btn" href="/api/sales/${sales[0].id}/ticket.pdf?mesa=1" target="_blank" rel="noopener">${icon('print')}Imprimir cuenta</a>` : ''}${v.state === 'open' && can('floor') ? html`<button class="btn pri" data-do="go">${icon(v.room ? 'table' : 'bag')}Ir a cobrar</button>` : html`<button class="btn pri" data-do="_close">Listo</button>`}`,
    actions: {
      tab: el => { tab = el.dataset.v; x.draw(); }, go: () => { x.close(); navigate(v.room ? 'salon' : 'mostrador'); },
      void: el => { x.close(); formSheet({title: `Anular cobro N° ${el.dataset.id}`, ic: 'trash', sub: `${sales.length > 1 ? 'Los demás cobros de la mesa no cambian. ' : ''}Devuelve el dinero al cliente por el mismo medio de pago: la app solo registra la anulación.`, label: 'Anular cobro', fields: [{name: 'reason', label: 'Motivo', required: true}], save: async d => { await post(`sales/${el.dataset.id}/void`, d); await reload?.(); toast('Cobro anulado'); }}); },
    }});
  return x;
}
