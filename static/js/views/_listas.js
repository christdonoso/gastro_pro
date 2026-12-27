// Listas de apertura y cierre: firmarlas, ver qué falta y revisar las ya firmadas.
import {day, get, html, icon, num, plural, post, sheet, time, toast} from '../core.js';

const bad = (i, v) => i.type === 'temp' && (v < i.min || v > i.max);
export const runBody = r => html`<div class="list">${r.answers.map((v, n) => { const i = r.items[n] || {text: `Control ${n + 1}`, type: typeof v === 'number' ? 'temp' : 'check'}, off = bad(i, v);
  return html`<div><span class="grow"><span class="strong">${i.text}</span>${i.type === 'temp' && i.min != null ? html`<br><span class="small mute">Debe estar entre ${i.min}° y ${i.max}°C</span>` : ''}</span>${i.type === 'temp' ? html`<span class="pill ${off ? 'red' : 'green'}">${icon(off ? 'alert' : 'check')}${num(v)} °C</span>` : html`<span class="pill green">${icon('check')}Marcado</span>`}</div>`; })}</div>
  ${r.note ? html`<p class="note ${r.alerts ? 'red' : ''}">${icon(r.alerts ? 'alert' : 'chat')}<span><strong>Observación</strong><br>${r.note}</span></p>` : ''}`;
export const runSheet = r => sheet({title: r.name, ic: 'list', tag: r.alerts ? html`<span class="pill red">${plural(r.alerts, 'alerta')}</span>` : html`<span class="pill green">Conforme</span>`, sub: `${r.moment_name} · ${day(r.date)} · firmó ${r.by || 'alguien ya eliminado'} a las ${time(r.at)}`, body: runBody(r)});

/** Completa y firma una lista. `done` se llama después de guardar. */
export function fillSheet(c, done) {
  const a = c.items.map((i, n) => c.done ? c.done.answers[n] : i.type === 'temp' ? '' : false); let note = '';
  const off = (i, n) => a[n] !== '' && bad(i, parseFloat(String(a[n]).replace(',', '.')));
  sheet({title: c.name, sub: `${c.moment_name} · ${c.items.length} controles`, body: () => html`${c.items.map((i, n) => i.type === 'temp' ? html`<label class="check" style="${off(i, n) ? 'border-color:#E11D48;background:#FFF1F2' : ''}"><span class="grow">${i.text}<br><small class="mute">Entre ${i.min}° y ${i.max}°C</small></span><input class="in" style="width:96px" inputmode="text" data-input="t" data-n="${n}" value="${a[n]}" placeholder="°C" aria-label="${i.text} en grados"></label>` : html`<label class="check"><input type="checkbox" data-change="c" data-n="${n}" ${a[n] ? html`checked` : ''}><span>${i.text}</span></label>`)}${c.items.some(off) ? html`<p class="note red">${icon('alert')}Temperatura fuera de rango. Escribe qué acción tomaste.</p>` : ''}<label class="field"><span>Observación</span><input class="in" data-input="note" value="${note}" maxlength="200"></label>`,
    foot: html`<button class="btn go" data-do="ok">Firmar lista</button>`, actions: x => ({c: el => { a[el.dataset.n] = el.checked; }, t: el => { a[el.dataset.n] = el.value; x.draw(); }, note: el => { note = el.value; }, ok: async () => { await post('team/checklists', {id: c.id, answers: a, note}); x.close(); await done(); toast(`${c.name}: lista completada`); }})});
}
/** Abre una lista por su número, desde cualquier pantalla. */
export async function signList(id, done) {
  const c = (await get('team/checklists')).rows.find(r => r.id === +id);
  if (!c) throw new Error('Esa lista ya no está activa.');
  fillSheet(c, done);
}
/** Listas de un momento con su estado. El botón usa la acción `sign`. */
export const listStatus = (lists, moment) => html`<div class="list">${lists.filter(l => l.moment === moment).map(l => html`<div data-key="c${l.id}"><span class="grow strong">${l.name}</span>${l.done ? html`<span class="pill green">${icon('check')}Firmada</span>` : html`<button class="btn sm pri" data-do="sign" data-id="${l.id}">Completar</button>`}</div>`)}</div>`;
