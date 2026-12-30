// Monitor de salón: qué mesa tiene platos listos, vengan de cocina o de barra, y quién está llamando.
import {get, html, icon, money, plural, post, setClock, since, toast} from '../core.js';
import {nag, play} from '../sound.js';
import {me} from '../app.js';
import {kdsBar} from './_monitor.js';
import {passCard, passGroups} from './_pase.js';

const LANES = [['sent', 'En preparación', 'Aún nada listo'], ['cooking', 'Parte lista', 'Puedes adelantar'], ['ready', 'Lista para servir', 'Sale completa']];
/** Avisa una sola vez cada cobro nuevo a quien atiende la mesa. Quien cobra ya lo vio en su pantalla. */
function paidNotices() {
  let known = null;
  return ({paid, orders}, all = false) => {
    const news = known ? paid.filter(p => !known.has(p.id) && p.by !== me.id && (all || p.waiter === me.id)) : [];
    known = new Set(paid.map(p => p.id));
    for (const p of news.reverse()) { const due = orders.find(o => o.table && o.table === p.table)?.due; toast(p.closed ? `${p.title}: cuenta pagada · ${money(p.total)}` : `${p.title}: pagaron ${money(p.total)}${due ? ` · faltan ${money(due)}` : ''}`, false, 8000); }
    if (news.length) { play('dispatched'); navigator.vibrate?.([80, 50, 80]); }
  };
}

export default ({draw, reload}) => {
  let s, floor, only = localStorage.passMine === '1', known = null, off, quiet;
  const notice = paidNotices();
  async function serve(lines) {
    for (const t of s.tickets) for (const l of t.lines) if (lines.includes(l.id)) { l.status = 'served'; known?.delete(l.id); }
    play('dispatched'); draw();
    try { await post('salon/serve', {lines}); } catch (e) { await reload(); throw e; }
  }
  return {
    topics: ['kitchen', 'salon'], ticks: true, layout: () => 'flush',
    async load() {
      [s, floor] = await Promise.all([get('kitchen'), get('salon')]); setClock(s.now);
      const next = new Set([...s.tickets.flatMap(t => t.lines.filter(l => l.status === 'ready').map(l => l.id)), ...floor.orders.filter(o => o.call).map(o => 'c' + o.id + o.call_at)]);
      if (known) { const fresh = [...next].filter(k => !known.has(k)); if (fresh.some(k => typeof k === 'number')) play('ready'); else if (fresh.length) play('incoming'); }
      known = next; notice(floor, !only);
    },
    mounted() { off = kdsBar.mount(draw); quiet = nag('ready', () => passGroups(s.tickets, floor.orders, only).some(g => g.n)); }, stop() { off?.(); quiet?.(); },
    actions: {...kdsBar.actions(draw), serve: el => serve(el.dataset.ids.split(',').map(Number)), mine: () => { only = !only; localStorage.passMine = only ? '1' : '0'; draw(); }, attended: async el => { await post(`orders/${el.dataset.id}/attended`); toast('Llamado atendido'); await reload(); }},
    render() {
      const all = passGroups(s.tickets, floor.orders, only), calls = floor.orders.filter(o => o.call);
      return html`<section class="kds">${kdsBar.mute()}<div class="kbar">${kdsBar.back()}${kdsBar.live()}<b class="pill green">${plural(all.reduce((n, g) => n + g.n, 0), 'producto')} por servir</b><span class="pill blue" title="${floor.guests} ${floor.guests === 1 ? 'persona sentada' : 'personas sentadas'} desde que se abrió la caja">${icon('users')}${plural(floor.guests, 'comensal', 'comensales')} en el turno</span><span class="grow"></span><button class="btn sm ${only ? 'pri' : ''}" data-do="mine" aria-pressed="${only}">${icon('user')}Solo mis mesas</button>${kdsBar.sound()}${kdsBar.full()}${kdsBar.clock()}</div>
        ${calls.length ? html`<div class="tape" style="background:var(--warn-s)"><span>Te llaman</span>${calls.map(o => html`<button class="tp mid" data-key="c${o.id}" data-do="attended" data-id="${o.id}" title="Marcar atendido"><i></i>${o.title}: ${o.call}<span>${since(o.call_at)}</span>${icon('check')}</button>`)}</div>` : ''}
        <div class="lanes">${LANES.map(([k, title, hint]) => { const list = all.filter(g => g.st === k); return html`<section class="lane ${k}" data-key="lane${k}"><header><i></i><h2 class="grow">${title}</h2><span class="small mute">${hint}</span><b class="num">${list.length}</b></header><div>${list.length ? list.map(g => passCard(g, floor)) : html`<p class="none">Sin comandas</p>`}</div></section>`; })}</div></section>`;
    },
  };
};
