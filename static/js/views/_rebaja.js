// Cortesías y descuentos. La misma hoja sirve para pedirlos, aplicarlos con permiso o corregir lo que pidió un garzón.
import {html, icon, money, seg, sheet} from '../core.js';

const WHY = ['Cortesía de la casa', 'Demora', 'Error nuestro', 'Cumpleaños', 'Cliente frecuente'];
const off = (base, pct) => Math.floor((2 * base * (100 - pct) + 100) / 200);
export const priceAfter = (kind, value, base) => kind === 'free' ? 0 : kind === 'price' ? +value || 0 : off(base, +value || 0);
/** «1 × Mojito» o «Toda la cuenta». */
export const whatFor = r => r.items.length ? r.items.map(i => `${i.qty} × ${i.name}`).join(', ') : 'Toda la cuenta';
export const howMuch = r => r.kind === 'free' ? 'Sin costo' : r.kind === 'pct' ? r.value ? `${r.value}% menos` : 'Sin descuento' : `A ${money(r.value)}`;

/**
 * lines: [{line, name, max, price}] con el precio de carta; whole: permite rebajar toda la cuenta; due: total de la cuenta.
 * start: {kind, value, items, reason}; label: texto del botón; send(datos): lo que hace.
 */
export function priceSheet({title, sub, lines, whole = true, due = 0, start = {}, note, label, send}) {
  const d = {kind: 'free', value: '', reason: '', ...start}, picked = Object.fromEntries((start.items || []).map(i => [i.line, i.qty]));
  lines = [...lines].sort((a, b) => !!picked[b.line] - !!picked[a.line]);
  let all = whole && !!start.items && !start.items.length;
  const one = () => d.kind === 'price', chosen = () => all && !one() ? [] : lines.filter(l => picked[l.line]);
  const saved = () => all && !one() ? due - priceAfter(d.kind, d.value, due) : chosen().reduce((t, l) => t + (l.price - Math.min(l.price, priceAfter(d.kind, d.value, l.price))) * picked[l.line], 0);
  const ready = () => (chosen().length || all && !one()) && (d.kind === 'free' || d.value !== '' && (one() ? +d.value <= chosen()[0]?.price : +d.value > 0 && +d.value <= 100)) && d.reason.trim();
  return sheet({title, sub, ic: 'tag', body: () => html`${note ? html`<p class="note">${icon('bell')}<span>${note}</span></p>` : ''}
      ${seg([['free', 'Cortesía'], ['pct', 'Descuento'], ['price', 'Precio especial']], d.kind, 'kind')}
      <div class="stack" style="gap:8px"><h3>${one() ? '¿Qué producto?' : '¿Qué se rebaja?'}</h3><div class="picks">${lines.map(l => { const n = picked[l.line], on = !!n && (!all || one()); return html`<div class="${on ? 'on' : ''}" data-key="p${l.line}"><button type="button" class="grow" data-do="pick" data-id="${l.line}" aria-pressed="${String(on)}"><i>${on ? icon('check') : ''}</i><span class="grow">${l.name}</span>${on && ready() ? html`<span class="num"><s>${money(l.price)}</s> <b class="ok">${money(priceAfter(d.kind, d.value, l.price))}</b></span>` : html`<span class="num mute">${money(l.price)}</span>`}</button>${on && l.max > 1 ? html`<div class="step sm"><button type="button" data-do="qty" data-id="${l.line}" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${n}</b><button type="button" data-do="qty" data-id="${l.line}" data-n="1" aria-label="Más">${icon('plus')}</button></div>` : ''}</div>`; })}${whole && !one() ? html`<div class="${all ? 'on' : ''}"><button type="button" class="grow" data-do="whole" aria-pressed="${String(all)}"><i>${all ? icon('check') : ''}</i><span class="grow">Toda la cuenta</span><span class="num mute">${money(due)}</span></button></div>` : ''}</div></div>
      ${d.kind === 'pct' ? html`<div class="stack" style="gap:8px"><h3>¿Cuánto?</h3><div class="opt">${[10, 15, 20, 50].map(n => html`<button type="button" data-do="pct" data-v="${n}" class="${+d.value === n ? 'on' : ''}">${n}%</button>`)}<span class="ins" style="width:110px"><input class="in" inputmode="numeric" data-input="value" value="${d.value}" placeholder="Otro" aria-label="Porcentaje de descuento"><i>%</i></span></div></div>` : one() ? html`<label class="field"><span>Precio nuevo por unidad</span><input class="in" inputmode="numeric" data-input="value" value="${d.value}" placeholder="$0"></label>` : ''}
      <div class="stack" style="gap:8px"><h3>Motivo</h3><div class="opt">${WHY.map(w => html`<button type="button" data-do="why" data-v="${w}" class="${d.reason === w ? 'on' : ''}">${w}</button>`)}</div><input class="in" data-input="reason" maxlength="140" value="${d.reason}" placeholder="O escribe qué pasó" aria-label="Motivo"></div>`,
    foot: () => html`<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" data-do="ok" ${ready() ? '' : html`disabled`}>${label}${saved() > 0 ? ` · −${money(saved())}` : ''}</button>`,
    actions: s => { const set = (k, v) => { d[k] = v; const i = s.el.querySelector(`[data-input=${k}]`); if (i) i.value = v; s.draw(); }; return {
      kind: el => { d.kind = el.dataset.v; d.value = ''; if (one()) { all = false; const first = Object.keys(picked)[0]; for (const k in picked) if (k !== first) delete picked[k]; } const i = s.el.querySelector('[data-input=value]'); if (i) i.value = ''; s.draw(); },
      pick: el => { const id = el.dataset.id, on = picked[id] && !(all && !one()); if (one()) for (const k in picked) delete picked[k]; all = false; if (on) delete picked[id]; else picked[id] = lines.find(l => l.line === +id).max; s.draw(); },
      qty: el => { const id = el.dataset.id; picked[id] = Math.max(1, Math.min(lines.find(l => l.line === +id).max, picked[id] + +el.dataset.n)); s.draw(); }, whole: () => { all = !all; for (const k in picked) delete picked[k]; s.draw(); },
      pct: el => set('value', el.dataset.v), value: el => { d.value = el.value.replace(/\D/g, ''); s.draw(); }, why: el => set('reason', el.dataset.v), reason: el => { d.reason = el.value; s.draw(); },
      ok: async () => { await send({kind: d.kind, value: +d.value || 0, reason: d.reason.trim(), items: chosen().map(l => ({line: l.line, qty: picked[l.line]}))}); s.close(); }}; }});
}
