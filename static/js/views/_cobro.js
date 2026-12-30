import {get, html, icon, money, post, sheet, toast, uid, seg} from '../core.js';
import {config} from '../app.js';
import {play} from '../sound.js';
import {tableClosed} from './_cierre.js';

const METHODS = [['debit', 'Débito', 'card'], ['credit', 'Crédito', 'card'], ['cash', 'Efectivo', 'cash'], ['transfer', 'Transferencia', 'swap']];

/** Cobro en una sola hoja: qué se paga, propina, puntos y medios de pago. */
export function checkout(order, done, account = 0) {
  let o = order;
  const accs = () => o.accounts.filter(a => open().some(l => l.seat === a.n)), pickAcc = n => { st.qty = {}; st.acc = n; open().filter(l => l.seat === n).forEach(l => { st.qty[l.id] = l.left; }); };
  const accName = n => o.accounts.find(a => a.n === n)?.name;
  const s0 = () => ({mode: 'all', parts: Math.max(2, o.guests), qty: {}, rate: config.tip_rate, custom: null, pays: [{method: 'debit', amount: null}], received: '', phone: '', coupon: null, code: '', points: null, key: uid(), extra: false});
  let st = s0();
  const half = (a, b) => Math.floor((2 * a + b) / (2 * b));
  const open = () => o.lines.filter(l => l.left > 0);
  const base = () => st.mode === 'all' ? o.due : st.mode === 'equal' ? half(o.due, st.parts) : open().reduce((t, l) => { const q = st.qty[l.id] || 0; return t + (q >= l.left ? l.due : Math.round(l.due * q / l.left)); }, 0);
  /** Quien gana y puede usar puntos: el cliente de la cuenta si se paga una sola; si no, el de la mesa. */
  const seats = () => new Set((['account', 'items'].includes(st.mode) ? open().filter(l => st.qty[l.id] > 0) : open()).map(l => l.seat));
  const own = n => o.members.find(m => m.seat === n), payer = () => { const all = [...seats()]; return all.length === 1 && own(all[0]) || o.customer; };
  const using = () => { const p = payer(); return !!p?.points && (st.points ?? p.redeem); };
  const calc = () => {
    const sub = base(), off = st.coupon ? Math.min(sub, st.coupon.kind === 'amount' ? st.coupon.value : half(sub * Math.min(100, st.coupon.value), 100)) : 0;
    const pts = using() ? Math.min(payer().points, sub - off) : 0, tip = st.custom ?? half(sub * st.rate, 100), total = sub - off - pts + tip;
    const fixed = st.pays.slice(0, -1).reduce((t, p) => t + (+p.amount || 0), 0);
    return {sub, off, pts, tip, total, rest: total - fixed};
  };
  const earns = c => Math.floor((c.sub - c.off - c.pts) * config.points_rate / 100);
  if (account && accs().some(a => a.n === account)) { st.mode = 'account'; pickAcc(account); }
  const s = sheet({title: `Cobrar ${o.title}`, sub: () => st.mode === 'account' ? `Solo la cuenta de ${accName(st.acc) || 'General'}` : o.label, ic: 'cash', body: () => {
    const c = calc(), last = st.pays.at(-1), who = payer(), others = who ? [] : [...seats()].map(own).filter(Boolean);
    const owed = o.lines.filter(l => !l.later && ['sent', 'cooking', 'ready'].includes(l.status)).reduce((n, l) => n + l.qty, 0);
    const later = o.lines.filter(l => l.later).reduce((n, l) => n + l.qty, 0);
    return html`${later ? html`<p class="note">${icon('pause')}<span><strong>${later === 1 ? 'Queda 1 unidad' : `Quedan ${later} unidades`} de un combo para después.</strong> Si cobras todo, se ${later === 1 ? 'envía' : 'envían'} a preparar de inmediato.</span></p>` : ''}${owed ? html`<p class="note amber">${icon('alert')}<span><strong>${owed === 1 ? 'Queda 1 producto' : `Quedan ${owed} productos`} sin marcar como ${owed === 1 ? 'entregado' : 'entregados'}.</strong> Puedes cobrar igual, pero la caja no se cierra hasta marcarlos en el Comandero o el Monitor de salón.</span></p>` : ''}${seg([['all', 'Todo'], ...(accs().length ? [['account', 'Por cuenta']] : []), ['equal', 'Partes iguales'], ['items', 'Por producto']], st.mode, 'mode')}
      ${st.mode === 'account' ? html`<div class="opt">${[...accs(), ...(open().some(l => !l.seat) ? [{n: 0, name: 'General'}] : [])].map(a => html`<button data-do="acc" data-n="${a.n}" class="${st.acc === a.n ? 'on' : ''}">${a.name} · ${money(open().filter(l => l.seat === a.n).reduce((t, l) => t + l.due, 0))}</button>`)}</div>` : ''}
      ${st.mode === 'equal' ? html`<div class="row between"><span>Personas que faltan por pagar</span><div class="step"><button data-do="parts" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${st.parts}</b><button data-do="parts" data-n="1" aria-label="Más">${icon('plus')}</button></div></div>` : ''}
      ${st.mode === 'items' ? html`<div class="list">${open().map(l => { const q = st.qty[l.id] || 0, whole = Number.isInteger(l.left); return html`<div data-key="i${l.id}"><button class="grow" style="text-align:left;min-height:40px" data-do="all" data-id="${l.id}"><span class="strong">${l.name}</span><br><span class="small mute">${l.left.toLocaleString('es-CL')} por pagar · ${money(l.due)}${accName(l.seat) ? ` · ${accName(l.seat)}` : ''}</span></button>${whole && l.left > 1 ? html`<div class="step sm"><button data-do="qty" data-id="${l.id}" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${q}</b><button data-do="qty" data-id="${l.id}" data-n="1" aria-label="Más">${icon('plus')}</button></div>` : html`<button class="btn sm ${q ? 'pri' : ''}" data-do="all" data-id="${l.id}">${q ? html`${icon('check')}Incluido` : 'Incluir'}</button>`}</div>`; })}</div>` : ''}
      <div><h3 style="margin-bottom:8px">Propina voluntaria</h3><div class="opt">${[...new Set([0, config.tip_rate, 15])].sort((a, b) => a - b).map(r => html`<button data-do="tip" data-r="${r}" class="${st.custom == null && st.rate === r ? 'on' : ''}">${r ? `${r}% · ${money(half(c.sub * r, 100))}` : 'Sin propina'}</button>`)}<input class="in" style="width:130px;min-height:44px" inputmode="numeric" placeholder="Otro monto" aria-label="Propina en pesos" data-input="custom" value="${st.custom ?? ''}"></div></div>
      ${config.points_rate || who?.points ? html`<div><h3 style="margin-bottom:8px">Puntos</h3>${who ? html`<div class="note ${using() ? 'green' : ''}" style="align-items:center">${icon('heart')}<span class="grow"><strong>${who.name}</strong><br>${who.points ? `Tiene ${money(who.points)} a favor` : 'Aún no tiene saldo'}${earns(c) ? ` · gana ${money(earns(c))} con este pago` : ''}${who.redeem ? html`<br><strong>Pidió usar sus puntos desde el QR: confirma que el número es suyo.</strong>` : ''}</span>${who.points ? html`<button class="btn sm ${using() ? '' : 'go'}" data-do="points">${using() ? 'No usar' : `Usar ${money(Math.min(who.points, c.sub - c.off))}`}</button>` : ''}</div>`
        : others.length ? html`<div class="note">${icon('heart')}<span>${others.map(m => m.name).join(', ')}: cada uno suma lo de su cuenta. Para usar puntos, cobra por cuenta.</span></div>`
        : html`<form class="row" data-submit="member"><input class="in grow" type="tel" inputmode="tel" autocomplete="off" data-input="phone" value="${st.phone}" placeholder="Celular del cliente (opcional)" aria-label="Celular del cliente para sumar puntos"><button class="btn">${icon('heart')}Sumar ${money(earns(c))}</button></form>`}</div>` : ''}
      <div class="stack"><h3>Medio de pago</h3>${st.pays.map((p, i) => html`<div class="stack" style="gap:8px"><div class="opt">${METHODS.map(([v, l, ic]) => html`<button data-do="method" data-i="${i}" data-v="${v}" class="${p.method === v ? 'on' : ''}">${icon(ic)} ${l}</button>`)}</div>
        ${st.pays.length > 1 ? html`<div class="row"><input class="in" inputmode="numeric" aria-label="Monto" data-input="amount" data-i="${i}" value="${i === st.pays.length - 1 ? c.rest : p.amount ?? ''}" ${i === st.pays.length - 1 ? html`disabled` : ''} placeholder="Monto"><button class="btn icon" data-do="drop" data-i="${i}" aria-label="Quitar medio">${icon('x')}</button></div>` : ''}</div>`)}
        <button class="btn sm" data-do="mix">${icon('plus')}Combinar con otro medio</button></div>
      ${last.method === 'cash' ? html`<div class="row"><label class="field grow"><span>Recibido en efectivo</span><input class="in" inputmode="numeric" data-input="received" value="${st.received}" placeholder="${money(c.rest)}"></label><div class="right"><span class="small mute">${st.received && +st.received < c.rest ? 'Falta' : 'Vuelto'}</span><div class="big num ${st.received && +st.received < c.rest ? 'bad' : ''}" style="font-size:22px">${money(Math.abs((+st.received || c.rest) - c.rest))}</div></div></div>` : ''}
      <button class="btn sm" data-do="extra" aria-expanded="${st.extra}">${icon('tag')}${st.coupon ? `Cupón ${st.code}` : 'Tengo un cupón'}</button>
      ${st.extra ? html`<div class="row"><input class="in" placeholder="Código de cupón" aria-label="Código de cupón" data-input="code" value="${st.code}"><button class="btn" data-do="coupon">${st.coupon ? 'Quitar' : 'Aplicar'}</button></div>` : ''}
      ${c.off + c.pts ? html`<div class="row between ok strong"><span>Descuento</span><span class="num">−${money(c.off + c.pts)}</span></div>` : ''}`;
  }, foot: () => { const c = calc(); return html`<button class="btn" data-do="_close">Volver</button><button class="btn go lg" data-do="pay" ${c.sub > 0 || (st.mode === 'all' && o.due === 0) ? '' : html`disabled`} ${c.rest < 0 ? html`disabled` : ''}>Cobrar ${money(c.total)}</button>`; },
  actions: s => ({
    mode: el => { st.mode = el.dataset.v; st.qty = {}; st.points = null; if (st.mode === 'account') pickAcc(accs()[0].n); s.draw(); }, acc: el => { st.points = null; pickAcc(+el.dataset.n); s.draw(); }, parts: el => { st.parts = Math.max(1, Math.min(60, st.parts + +el.dataset.n)); s.draw(); },
    qty: el => { const l = o.lines.find(x => x.id === +el.dataset.id); st.qty[l.id] = Math.max(0, Math.min(l.left, (st.qty[l.id] || 0) + +el.dataset.n)); s.draw(); }, all: el => { const l = o.lines.find(x => x.id === +el.dataset.id); st.qty[l.id] = st.qty[l.id] ? 0 : l.left; s.draw(); },
    tip: el => { st.rate = +el.dataset.r; st.custom = null; const i = s.el.querySelector('[data-input=custom]'); i.value = ''; s.draw(); }, custom: el => { const v = el.value.replace(/\D/g, ''); st.custom = v === '' ? null : +v; s.draw(); },
    method: el => { st.pays[el.dataset.i].method = el.dataset.v; s.draw(); }, amount: el => { st.pays[el.dataset.i].amount = +el.value.replace(/\D/g, '') || 0; s.draw(); }, mix: () => { st.pays.at(-1).amount = Math.round(calc().rest / 2); st.pays.push({method: 'cash', amount: null}); s.draw(); }, drop: el => { st.pays.splice(el.dataset.i, 1); s.draw(); },
    received: el => { st.received = el.value.replace(/\D/g, ''); s.draw(); }, extra: () => { st.extra = !st.extra; s.draw(); }, code: el => { st.code = el.value; }, points: () => { st.points = !using(); s.draw(); }, phone: el => { st.phone = el.value; },
    member: async () => { o = await post(`orders/${o.id}/customer`, {phone: st.phone, ...(st.mode === 'account' ? {seat: st.acc} : {})}); st.phone = ''; done(o); s.draw(); },
    coupon: async () => { st.coupon = st.coupon ? null : await get('coupon', {order: o.id, code: st.code, ...(seats().size === 1 ? {seat: [...seats()][0]} : {})}); s.draw(); },
    pay: async () => {
      const c = calc(), payments = st.pays.map((p, i) => ({method: p.method, amount: i === st.pays.length - 1 ? c.rest : +p.amount || 0})).filter(p => p.amount > 0);
      const seat = st.mode === 'account' ? st.acc : null, r = await post(`orders/${o.id}/checkout`, {key: st.key, mode: st.mode === 'account' ? 'items' : st.mode, parts: st.parts, items: Object.entries(st.qty).filter(([, q]) => q > 0).map(([line, qty]) => ({line: +line, qty})), tip: c.tip, points: c.pts, coupon: st.coupon?.code, payments});
      play('dispatched'); navigator.vibrate?.(40);
      if (r.closed) { s.close(); done(null); tableClosed(r.closing, st.pays.at(-1).method === 'cash' ? Math.max(0, (+st.received || c.rest) - c.rest) : 0); } else if (seat != null) { const name = accName(seat) || 'General'; s.close(); o = r.order; done(o); toast(`Cuenta de ${name} pagada · ${money(r.total)}. Faltan ${money(o.due)}`, false, 5000); } else { toast(`Pagaron ${money(r.total)} · faltan ${money(r.order.due)}`, false, 5000); const parts = st.parts, equal = st.mode === 'equal'; o = r.order; done(o); st = s0(); if (equal) Object.assign(st, {mode: 'equal', parts: Math.max(1, parts - 1)}); s.draw(); }
    },
  })});
}
