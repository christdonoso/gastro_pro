import {empty, get, html, icon, mins, money, opts, setClock, time} from '../core.js';
import {config} from '../app.js';
import {loadMenu, orderPanel} from './_orden.js';
import {signList} from './_listas.js';
import {closedRoom} from './_mesas.js';

/** Venta sin mesa: barra, vitrina o consumo rápido. Usa el mismo comandero del salón. */
export default ({draw, reload, root}) => {
  let s, sel = null, panel = null, draft = null;
  const opened = () => s.registers.filter(r => r.open), many = () => s.registers.length > 1, pickReg = () => (opened().find(r => r.id === +localStorage.caja) || opened()[0])?.id;
  const find = () => s.orders.find(o => o.id === sel);
  function show(id) {
    sel = id;
    panel = orderPanel({key: id ? `o${id}` : 'new', title: draft?.label || 'Venta de mostrador', order: find, table: () => null, names: () => s.names, waiters: () => s.waiters, closed: () => !(find() ? s.registers.find(r => r.id === find().register)?.open : s.cash_open), overdue: () => s.shift.overdue, draw,
      create: async () => ({...draft}), changed: o => { if (!o) { sel = panel = null; return reload(); } const i = s.orders.findIndex(x => x.id === o.id); i < 0 ? s.orders.push(o) : s.orders[i] = o; if (!sel) return show(o.id); draw(); }, close: () => { sel = panel = null; draw(); }});
    draw();
    panel.focus(root);
  }
  const own = {
    sign: el => signList(el.dataset.id, reload),
    open: el => show(+el.dataset.id),
    make: () => { draft = {label: `Mostrador ${time(new Date())}`, register: pickReg()}; show(null); },
    reg: el => { localStorage.caja = el.value; if (draft) draft.register = +el.value; draw(); },
  };
  return {
    topics: ['salon', 'kitchen'], ticks: true, layout: () => 'flush',
    async load() { [s] = await Promise.all([get('salon'), panel ? null : loadMenu('barra')]); setClock(s.now); if (sel && !find()) sel = panel = null; },
    render() {
      if (!s.cash_open) return html`<section class="floor">${closedRoom(s.orders.filter(o => !o.table), s.shift)}</section>${panel ? html`<aside class="panel">${panel.render()}</aside>` : ''}`;
      const busy = o => o.lines.some(l => l.status === 'sent' || l.status === 'cooking'), list = s.orders.filter(o => !o.table), cols = [['En preparación', list.filter(busy)], ['Listas para entregar', list.filter(o => !busy(o))]];
      return html`<section class="floor"><div class="bar-top"><span class="grow mute">${list.length} en curso</span>${opened().length > 1 ? html`<select class="in" style="width:auto" data-change="reg" aria-label="Caja de la venta">${opts(opened(), pickReg())}</select>` : ''}<button class="btn pri" data-do="make">${icon('plus')}Nueva venta</button></div><div style="overflow:auto;flex:1;padding:4px 16px 20px">${list.length ? html`<div class="grid" style="--min:250px;align-items:start">${cols.map(([t, l]) => html`<div class="stack"><h3>${t} <span class="pill">${l.length}</span></h3>${l.map(o => html`<article class="card stack" data-key="o${o.id}" style="gap:8px"><button style="text-align:left" data-do="open" data-id="${o.id}"><span class="row between"><strong class="strong">${o.label}</strong><span class="pill ${mins(o.opened_at) > config.counter_alert ? 'red' : ''}">${mins(o.opened_at)} min</span></span><span class="small mute">${many() ? `${s.registers.find(r => r.id === o.register)?.name || ''} · ` : ''}${o.lines.map(l => `${l.qty} ${l.name}`).join(', ')}</span></button><div class="row between"><strong class="strong num">${money(o.due)}</strong><button class="btn sm" data-do="open" data-id="${o.id}">Abrir</button></div></article>`)}</div>`)}</div>` : empty('cash', 'Sin ventas en curso', 'Vende aquí lo que no va a una mesa.', html`<button class="btn pri" data-do="make">Nueva venta</button>`)}</div></section>${panel ? html`<aside class="panel">${panel.render()}</aside>` : ''}`;
    },
    mounted() { root.onkeydown = e => panel?.key(e); }, stop() { root.onkeydown = null; },
    actions: new Proxy(own, {get: (o, k) => o[k] || panel?.actions[k]}),
  };
};
