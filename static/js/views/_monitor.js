// Monitor de producción: una comanda avanza por En espera → En preparación → Lista para retiro. Entregar es tarea del salón. Cocina y barra usan el mismo motor.
import {empty, get, html, icon, mins, norm, num, online, plural, post, secs, setClock, sheet, since, toast} from '../core.js';
import {can, config} from '../app.js';
import {audio, nag, play, setPrefs, unlock} from '../sound.js';
import {soundSheet} from './_avisos.js';

const REASONS = ['Cancelación del cliente', 'Cambio de comanda o mesa', 'Insumo agotado', 'Comanda duplicada'];
const LANES = [['sent', 'En espera', 'Más antigua primero'], ['cooking', 'En preparación', ''], ['ready', 'Listas para retiro', '']];

export const kdsBar = {
  sound: () => html`<button class="btn sm ${!audio.on ? 'red' : audio.blocked ? 'pri' : 'tint'}" data-do="sound" aria-pressed="${audio.on}">${icon(audio.on ? 'volume' : 'mute')}<span>${!audio.on ? 'Silenciado' : audio.blocked ? 'Activar sonido' : 'Sonido activo'}</span></button><button class="btn sm icon" data-do="soundSet" aria-label="Configurar el sonido" title="Configurar el sonido">${icon('chev')}</button>`,
  /** Franja que no pasa inadvertida: sin un toque, el navegador deja el monitor mudo. */
  mute: () => audio.blocked ? html`<button class="askbar" data-do="sound">${icon('volume')}Toca aquí para activar el sonido de este monitor</button>` : '',
  full: () => html`<button class="btn sm icon" data-do="full" aria-label="Pantalla completa" title="Pantalla completa">${icon('full')}</button>`,
  clock: () => html`<span class="clock">${icon('clock')}<span data-now>${new Date().toLocaleTimeString('es-CL', {hour: '2-digit', minute: '2-digit', hour12: false})}</span></span>`,
  live: () => html`<span class="live ${navigator.onLine ? '' : 'off'}">${navigator.onLine ? 'En vivo' : 'Sin conexión'}</span>`,
  actions: draw => ({
    sound: async () => { if (audio.blocked || audio.fresh) { await unlock(); play('ready'); } else { setPrefs({on: !audio.on}); if (audio.on) { await unlock(); play('ready'); } } draw(); }, soundSet: soundSheet,
    full: async () => { const on = document.body.classList.toggle('mono'); try { on ? await document.documentElement.requestFullscreen?.() : document.fullscreenElement && await document.exitFullscreen(); } catch { /* sin permiso: queda sin menús igual */ } },
  }),
  mount(draw) {
    audio.change = draw; online.awake = true; unlock(); // sigue atento aunque la ventana quede detrás de otra
    const f = () => { if (!document.fullscreenElement) document.body.classList.remove('mono'); };
    document.addEventListener('fullscreenchange', f);
    return () => { audio.change = () => {}; online.awake = false; document.removeEventListener('fullscreenchange', f); if (document.fullscreenElement) document.exitFullscreen(); };
  },
};

export default ({area, name}) => ({draw, reload, root}) => {
  let s, menu, stats, only = '', known = null, off, quiet, calm;
  const limit = k => config[`${area === 'barra' ? 'bar' : 'kitchen'}_${k}`];
  const match = l => !only || (only[0] === 's' ? l.station === +only.slice(1) : l.category === +only.slice(1));
  const mine = t => t.lines.filter(match), cook = can('kitchen');
  const stage = ls => { const live = ls.filter(l => l.status !== 'served'); return !live.length ? '' : live.every(l => l.status === 'ready') ? 'ready' : live.some(l => l.status !== 'sent') || ls.some(l => l.status === 'served') ? 'cooking' : 'sent'; };
  // El umbral crece con el plato más lento, para no marcar en rojo algo que aún está a tiempo.
  const tone = (t, ls) => { const slow = Math.max(0, ...ls.map(l => l.cook)), n = mins(t.fired_at); return n >= Math.max(limit('late'), slow) ? 'late' : n >= Math.max(limit('mid'), slow * .7) ? 'mid' : ''; };
  const TONE = {late: 'Urgente', mid: 'Con retraso', '': 'A tiempo'};
  const cut = t => t.voided.filter(match), fresh = t => cut(t).filter(l => !l.seen);
  let told = new Set();
  const remember = () => { told = new Set(s.tickets.flatMap(t => t.voided.map(l => l.id))); known = new Map(s.tickets.flatMap(t => t.lines.map(l => [l.id, l.status]))); };
  /** Un solo sonido por actualización, el más importante. */
  function listen() {
    if (!known) return remember();
    const now = s.tickets.flatMap(t => t.lines), ids = new Set(now.map(l => l.id));
    if (s.tickets.some(t => t.voided.some(l => !l.seen && !told.has(l.id)))) play('cancelled');
    else if (now.some(l => !known.has(l.id))) play('incoming');
    else if (now.some(l => l.status === 'ready' && known.get(l.id) !== 'ready')) play('ready');
    else if (now.some(l => l.status === 'cooking' && known.get(l.id) === 'sent')) play('started');
    else if (now.some(l => l.status === 'served' && known.get(l.id) !== 'served') || [...known].some(([id, st]) => st === 'ready' && !ids.has(id) && !s.tickets.some(t => t.voided.some(l => l.id === id)))) play('dispatched');
    remember();
  }
  async function advance(lines, status) {
    if (!lines.length) return;
    const at = new Date().toISOString();
    for (const t of s.tickets) for (const l of t.lines) if (lines.includes(l.id)) { l.status = status; if (status === 'cooking') l.started_at = at; if (status === 'ready') l.ready_at = at; }
    remember(); play({cooking: 'started', ready: 'ready'}[status]); draw();
    try { await post('kitchen/advance', {lines, status}); } catch (e) { await reload(); throw e; }
  }
  const pick = (t, states) => mine(t).filter(l => states.includes(l.status)).map(l => l.id);

  const gone = t => cut(t).map(l => html`<div class="kl off" data-key="v${l.id}"><b class="num">${l.qty}</b><div class="n"><strong><s>${l.name}</s></strong>${l.mods.length || l.note ? html`<span class="small mute">${[...l.mods, l.note].filter(Boolean).join(' · ')}</span><br>` : ''}<span class="pill red">${icon('x')}Anulado · ${l.reason}</span></div></div>`);
  const alarm = t => fresh(t).length ? html`<div class="stop">${icon('alert')}<strong class="grow">${fresh(t).some(l => l.started) ? 'Anulado: detener preparación' : 'Anulado: no preparar'}</strong>${cook ? html`<button class="btn" data-do="seen" data-id="${t.id}">${icon('check')}Entendido</button>` : ''}</div>` : '';
  /** Comanda sin nada vigente: queda a la vista hasta que alguien confirme. */
  const ghost = t => html`<article class="tk late" id="tk${t.id}" data-key="x${t.id}"><div class="tp0"><span>COMANDA ANULADA</span><span>${since(fresh(t)[0].at)}</span></div>
      <div class="hd"><div><strong>${t.title}</strong><small>${[t.label, t.waiter].filter(Boolean).join(' · ')}</small></div><div><small>#${t.id}</small></div></div>${alarm(t)}${gone(t)}</article>`;
  function ticket({t, ls, st}, place) {
    const c = st === 'ready' ? 'done' : tone(t, ls), other = t.lines.length - ls.length, ready = ls.filter(l => l.status === 'ready').length, hold = st === 'sent' && Math.ceil((Math.min(...ls.map(l => new Date(l.start_at))) - Date.now()) / 6e4);
    const ribbon = st === 'ready' ? 'PARA RETIRO' : st === 'cooking' ? `EN PREPARACIÓN${ready ? ` · ${ready} DE ${ls.length} LISTOS` : ''}` : place ? `EN ESPERA · N.º ${place + 1}` : 'SIGUIENTE';
    const last = ls.reduce((m, l) => l.ready_at > m ? l.ready_at : m, '');
    return html`<article class="tk ${c}" id="tk${t.id}" data-key="k${t.id}"><div class="tp0"><span>${ribbon}</span><span>${st === 'ready' ? html`Espera ${since(last || t.fired_at)}` : TONE[c]}</span></div>
      <div class="hd"><div><strong>${t.title}</strong><small>${[t.label, t.waiter].filter(Boolean).join(' · ')}</small></div><div><strong class="num">${since(t.fired_at)}</strong><small>#${t.id}</small></div></div>
      ${alarm(t)}${t.allergies ? html`<div class="note red" style="border-radius:0;border-width:0 0 1px">${icon('alert')}<strong>Alergia: ${t.allergies}</strong></div>` : ''}
      ${ls.map(l => html`<div class="kl ${l.status}" data-key="i${l.id}"><b class="num">${l.qty}</b><button class="n" data-do="tap" data-id="${l.id}" ${cook && l.status !== 'served' ? '' : html`disabled`} title="${{sent: 'Empezar', cooking: 'Marcar listo', ready: 'Devolver a preparación'}[l.status] || ''}"><strong>${l.name}</strong>${l.mods.length ? html`<em>${l.mods.join(' · ')}</em>` : ''}${l.note ? html`<em>${l.note}</em>` : ''}${l.account ? html`<span class="small mute">Para ${l.account}</span>` : ''}
        ${st !== 'cooking' ? '' : l.status === 'cooking' ? html`<span class="pill blue">${icon('fire')}${since(l.started_at)} de ${l.cook} min</span>` : l.status === 'ready' ? html`<span class="pill green">${icon('check')}Listo</span>` : l.status === 'sent' ? html`<span class="pill amber">En espera</span>` : html`<span class="pill">Entregado</span>`}</button><button class="rb" data-do="recipe" data-id="${l.product}" aria-label="Ver receta de ${l.name}" title="Receta">${icon('book')}</button></div>`)}
      ${gone(t)}${other ? html`<p class="small mute" style="padding:8px 13px 0">+${plural(other, 'producto')} fuera de este filtro</p>` : ''}${hold > 0 ? html`<p class="small warn" style="padding:8px 13px 0">Puede esperar ${hold} min para salir junto a la mesa.</p>` : ''}
      <footer>${st === 'sent' ? html`<button class="btn cook grow" data-do="step" data-id="${t.id}" data-s="cooking" ${cook ? '' : html`disabled`}>${icon('play')}Empezar</button>` : st === 'cooking' ? html`<button class="btn go grow" data-do="step" data-id="${t.id}" data-s="ready" ${cook ? '' : html`disabled`}>${icon('check')}Marcar lista</button>` : html`<span class="grow small strong ok row" style="gap:7px">${icon('bell')}La retira el salón</span>${cook ? html`<button class="btn sm" data-do="undo" data-id="${t.id}">${icon('back')}Devolver</button>` : ''}`}
        ${cook && st !== 'ready' ? html`<button class="btn red icon" data-do="void" data-id="${t.id}" aria-label="Anular" title="Anular">${icon('trash')}</button>` : ''}</footer></article>`;
  }
  const actions = {
    ...kdsBar.actions(draw),
    only: el => { only = el.dataset.v; draw(); },
    tap: el => { const l = s.tickets.flatMap(t => t.lines).find(x => x.id === +el.dataset.id); return l.status === 'ready' ? actions.back([l.id]) : advance([l.id], l.status === 'sent' ? 'cooking' : 'ready'); },
    step: el => { const t = s.tickets.find(x => x.id === +el.dataset.id), to = el.dataset.s; return advance(pick(t, {cooking: ['sent'], ready: ['sent', 'cooking']}[to]), to); },
    undo: el => actions.back(pick(s.tickets.find(x => x.id === +el.dataset.id), ['ready'])),
    seen: async el => { const lines = fresh(s.tickets.find(x => x.id === +el.dataset.id)).map(l => l.id); for (const t of s.tickets) for (const l of t.voided) if (lines.includes(l.id)) l.seen = true; draw(); try { await post('kitchen/seen', {lines}); } catch (e) { await reload(); throw e; } },
    back: async lines => { await post('kitchen/undo', {lines}); known = null; await reload(); toast('De vuelta en preparación'); },
    jump: el => { const c = root.querySelector(`#tk${el.dataset.id}`); if (!c) return; c.scrollIntoView({behavior: 'smooth', block: 'center', inline: 'center'}); c.classList.add('flash'); setTimeout(() => c.classList.remove('flash'), 1400); },
    recipe: async el => { const r = await get(`kitchen/recipe/${el.dataset.id}`); sheet({title: r.name, ic: 'book', sub: `${r.category} · ${r.station} · ${r.cook} min`, body: html`${r.image ? html`<img src="${r.image}" alt="" style="width:100%;max-height:230px;object-fit:cover;border-radius:16px">` : ''}${r.allergens ? html`<p class="note red">${icon('alert')}Contiene: ${r.allergens}</p>` : ''}${r.description ? html`<p>${r.description}</p>` : ''}${r.rows.length ? html`<div class="list">${r.rows.map(x => html`<div><span class="grow strong">${x.name}${x.prep ? html` <span class="pill violet">Preparación</span>` : ''}</span><span class="num">${num(x.quantity)} ${x.unit}</span></div>`)}</div>` : html`<p class="mute">Este producto aún no tiene receta.</p>`}`}); },
    void: el => {
      const t = s.tickets.find(x => x.id === +el.dataset.id), ls = mine(t).filter(l => l.status === 'sent' || l.status === 'cooking'), sel = new Set(ls.map(l => l.id)); let reason = '';
      sheet({title: `Anular en ${t.title}`, ic: 'trash', sub: 'Se descuenta de la cuenta y queda registrado con tu nombre.', body: () => html`<div class="opt">${ls.map(l => html`<button data-do="pick" data-id="${l.id}" class="${sel.has(l.id) ? 'on' : ''}">${l.qty} × ${l.name}</button>`)}</div><div><h3 style="margin-bottom:8px">Motivo</h3><div class="opt">${REASONS.map(r => html`<button data-do="why" data-r="${r}" class="${reason === r ? 'on' : ''}">${r}</button>`)}</div></div>`,
        foot: () => html`<button class="btn" data-do="_close">Volver</button><button class="btn red" data-do="ok" ${sel.size && reason ? '' : html`disabled`}>Anular ${plural(sel.size, 'producto')}</button>`,
        actions: x => ({pick: b => { const id = +b.dataset.id; sel.has(id) ? sel.delete(id) : sel.add(id); x.draw(); }, why: b => { reason = b.dataset.r; x.draw(); }, ok: async () => { for (const id of sel) await post(`lines/${id}/void`, {reason, seen: true}); x.close(); toast('Productos anulados'); await reload(); }})});
    },
    stock: () => { let q = ''; const rows = () => menu.products.filter(p => menu.stations.find(x => x.id === p.station)?.area === area && norm(p.name).includes(norm(q))).sort((a, b) => a.available - b.available);
      sheet({title: 'Disponibilidad', ic: 'pause', sub: 'Pausa un producto y desaparece al instante de la carta y del comandero.', body: () => html`<label class="search">${icon('search')}<input class="in" data-input="q" placeholder="Buscar producto" aria-label="Buscar producto"></label><div class="list">${rows().map(p => html`<div data-key="s${p.id}"><span class="grow strong">${p.name}</span>${p.stock_out ? html`<span class="pill red">Sin insumos</span>` : ''}${can('kitchen', 'menu') ? html`<button class="btn sm ${p.paused ? 'pri' : ''}" data-do="pause" data-id="${p.id}">${p.paused ? 'Reactivar' : 'Pausar'}</button>` : ''}</div>`)}</div>`,
        actions: x => ({q: el => { q = el.value; x.draw(); }, pause: async el => { const p = menu.products.find(v => v.id === +el.dataset.id); p.paused = (await post(`menu/${p.id}/pause`)).paused; p.available = !p.paused && !p.stock_out; x.draw(); toast(p.paused ? `${p.name} pausado` : `${p.name} disponible`); }})}); },
    metrics: async () => { const m = await get('kitchen/metrics', {area}), top = Math.max(1, ...m.leaders.map(l => l.value)), cell = (l, v, h) => html`<div class="card stack" style="gap:3px"><span class="small mute strong">${l}</span><b class="big num">${v}</b>${h ? html`<span class="small mute">${h}</span>` : ''}</div>`;
      sheet({title: `Métricas de ${name.toLowerCase()}`, ic: 'chart', sub: 'Turno de hoy.', wide: true, body: html`<div class="grid" style="--min:140px">${cell('Despachadas', m.done)}${cell('Última hora', m.hour)}${cell('Unidades', m.units)}${cell('Anuladas', m.voided)}</div>
        <h3>Tiempo promedio por etapa</h3><div class="grid" style="--min:140px">${cell('Espera', secs(m.wait), 'hasta empezar')}${cell('Preparación', secs(m.cook), 'hasta estar lista')}${cell('Retiro', secs(m.pick), 'hasta entregar')}${cell('Total', secs(m.total), 'de punta a punta')}</div>
        ${m.fifo != null ? html`<p class="note ${m.fifo >= 80 ? 'green' : 'amber'}">${icon('swap')}Orden de llegada respetado en el ${m.fifo}% de las comandas.</p>` : ''}
        ${m.leaders.length ? html`<h3>Lo que más sale</h3><div class="stack" style="gap:9px">${m.leaders.map(l => html`<div><div class="row between small strong"><span>${l.name}</span><span class="num">${l.value}</span></div><div style="height:8px;border-radius:9px;background:var(--soft);margin-top:4px"><i style="display:block;height:100%;border-radius:9px;background:var(--brand);width:${l.value / top * 100}%"></i></div></div>`)}</div>` : ''}`}); },
  };
  return {
    topics: ['kitchen', 'menu'], ticks: true, layout: () => 'flush', actions,
    async load() { [s, menu, stats] = await Promise.all([get('kitchen', {area}), get('menu'), get('kitchen/metrics', {area})]); setClock(s.now); listen(); },
    mounted() { off = kdsBar.mount(draw); quiet = nag('incoming', () => s.tickets.some(t => stage(mine(t)) === 'sent')); calm = nag('cancelled', () => s.tickets.some(t => fresh(t).length)); }, stop() { off?.(); quiet?.(); calm?.(); },
    render() {
      const rows = s.tickets.map(t => { const ls = mine(t); return {t, ls, st: stage(ls)}; }).filter(r => r.st), by = k => rows.filter(r => r.st === k), dead = s.tickets.filter(t => !stage(mine(t)) && fresh(t).length), deadIn = k => dead.filter(t => k === (fresh(t).some(l => l.started) ? 'cooking' : 'sent')), wait = by('sent'), queue = [...wait, ...by('cooking')].sort((a, b) => a.t.fired_at < b.t.fired_at ? -1 : 1);
      const stations = menu.stations.filter(x => x.area === area), cats = menu.categories.filter(c => s.tickets.some(t => t.lines.some(l => l.category === c.id))), paused = menu.products.filter(p => !p.available && stations.some(x => x.id === p.station)).length, hidden = s.tickets.filter(t => t.lines.length && !mine(t).length || t.voided.some(l => !l.seen && !match(l))).length;
      const kpi = (i, label, value) => html`<div><i>${icon(i)}</i><p><span>${label}</span><b class="num">${value}</b></p></div>`;
      return html`<section class="kds">${kdsBar.mute()}<div class="kbar">${kdsBar.live()}<b class="pill blue">${plural(rows.length, 'comanda')}</b>${wait.length >= config.rush_count ? html`<span class="pill red">${icon('fire')}Alta demanda</span>` : ''}<span class="grow"></span>
          <button class="btn sm" data-do="stock">${icon('pause')}Pausados${paused ? html`<b class="num">${paused}</b>` : ''}</button><button class="btn sm" data-do="metrics">${icon('chart')}Métricas</button>${kdsBar.sound()}${kdsBar.full()}${kdsBar.clock()}</div>
        <div class="kpis">${kpi('clock', 'En espera', wait.length)}${kpi('alert', 'Máxima espera', wait.length ? since(wait[0].t.fired_at) : '—')}${kpi('fire', 'Promedio de despacho', secs(stats.total))}${kpi('swap', 'Orden de llegada', stats.fifo == null ? '—' : stats.fifo + '%')}${kpi('chart', 'Última hora', plural(stats.hour, 'despacho'))}</div>
        ${stations.length > 1 || cats.length > 1 ? html`<div class="chips" style="padding:9px 16px;background:#fff;border-bottom:1px solid var(--line)"><button class="chip ${only ? '' : 'on'}" data-do="only" data-v="">Todo</button>${stations.length > 1 ? stations.map(x => html`<button class="chip ${only === 's' + x.id ? 'on' : ''}" data-do="only" data-v="s${x.id}"><i style="width:9px;height:9px;border-radius:50%;background:${x.color}"></i>${x.name}</button>`) : cats.map(c => html`<button class="chip ${only === 'c' + c.id ? 'on' : ''}" data-do="only" data-v="c${c.id}">${icon(c.icon)}${c.name}</button>`)}${only && hidden ? html`<span class="pill amber" style="align-self:center">Filtro activo: ${plural(hidden, 'comanda')} sin mostrar</span>` : ''}</div>` : ''}
        <div class="tape" aria-label="Comandas por orden de llegada"><span>Cola de llegada</span>${queue.length ? queue.map(({t, ls, st}) => html`<button class="tp ${st} ${tone(t, ls)}" data-key="q${t.id}" data-do="jump" data-id="${t.id}"><i></i>${t.title}<span>${since(t.fired_at)}</span></button>`) : html`<span class="mute" style="text-transform:none;letter-spacing:0;font-weight:600">Sin comandas pendientes</span>`}</div>
        <div class="lanes">${LANES.map(([k, title, hint]) => { const list = by(k), lost = deadIn(k); return html`<section class="lane ${k}" data-key="lane${k}"><header><i></i><h2 class="grow">${title}</h2>${hint ? html`<span class="small mute">${hint}</span>` : ''}<b class="num">${list.length}</b></header><div>${lost.map(ghost)}${list.length || lost.length ? list.map((r, n) => ticket(r, n)) : html`<p class="none">Sin comandas</p>`}</div></section>`; })}</div></section>`;
    },
  };
};
