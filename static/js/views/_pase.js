// Lo que sale de cocina y barra, agrupado por mesa. Lo usan el monitor de salón y el comandero: son los únicos que entregan.
import {html, icon, mins, since} from '../core.js';
import {can, config, me} from '../app.js';

const STATE = {ready: ['green', 'Listo'], cooking: ['blue', 'Preparando'], sent: ['amber', 'En espera']};
/** Une cocina y barra en una sola comanda por mesa y tiempo. */
export function passGroups(tickets, orders, mine) {
  const map = new Map();
  for (const t of tickets) { const k = `${t.order}-${t.course}`, g = map.get(k) || {...t, key: k, lines: []}; g.lines.push(...t.lines.filter(l => l.status !== 'served')); map.set(k, g); }
  return [...map.values()].filter(g => g.lines.length && (!mine || orders.find(o => o.id === g.order)?.waiter === me.id)).map(g => { const n = g.lines.filter(l => l.status === 'ready').length; return {...g, n, st: n === g.lines.length ? 'ready' : n ? 'cooking' : 'sent'}; });
}
export function passCard(g, floor, extra = '') {
  const first = g.lines.filter(l => l.ready_at).map(l => l.ready_at).sort()[0], slow = first && mins(first) >= config.pickup_alert, serve = can('floor');
  return html`<article class="tk ${g.st === 'ready' ? slow ? 'late' : 'done' : g.st === 'cooking' ? 'mid' : ''}" data-key="g${g.key}"><div class="tp0"><span>${g.st === 'ready' ? 'LLEVAR AHORA' : g.n ? `${g.n} DE ${g.lines.length} LISTOS` : 'EN PREPARACIÓN'}</span>${first ? html`<span>Lista hace ${since(first)}</span>` : ''}</div>
      <div class="hd"><div><strong>${g.title}</strong><small>${[g.label, floor.names[floor.orders.find(o => o.id === g.order)?.waiter] || g.waiter].filter(Boolean).join(' · ')}</small></div><div><strong class="num">${since(g.fired_at)}</strong><small>desde el envío</small></div></div>
      ${g.lines.map(l => html`<div class="kl ${l.status === 'ready' ? 'cooking' : ''}" data-key="i${l.id}"><b class="num">${l.qty}</b><div class="n"><strong>${l.name}</strong>${l.mods.length || l.note ? html`<em>${[...l.mods, l.note].filter(Boolean).join(' · ')}</em>` : ''}${l.remake ? html`<span class="pill ${l.fix ? 'violet' : 'red'}">${icon('back')}${l.fix ? 'Arreglo' : 'Reposición'}</span> ` : ''}<span class="small mute">${l.area === 'barra' ? 'Barra' : 'Cocina'}${l.account ? ` · para ${l.account}` : ''}</span></div><span class="pill ${STATE[l.status][0]}">${STATE[l.status][1]}</span>${serve && l.status === 'ready' && g.n < g.lines.length ? html`<button class="rb" data-do="serve" data-ids="${l.id}" aria-label="Entregar ${l.name}">${icon('check')}</button>` : ''}</div>`)}
      ${serve && g.n || extra ? html`<footer>${serve && g.n ? html`<button class="btn ${g.st === 'ready' ? 'go' : ''} grow" data-do="serve" data-ids="${g.lines.filter(l => l.status === 'ready').map(l => l.id).join()}">${icon('check')}${g.st === 'ready' ? 'Entregada en la mesa' : g.n === 1 ? 'Entregar lo listo' : `Entregar los ${g.n} listos`}</button>` : ''}${extra}</footer>` : ''}</article>`;
}
