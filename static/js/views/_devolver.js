// Devolución de un producto, pagado o no. La usan el comandero y la ficha de una venta.
import {html, icon, money, post, sheet, toast} from '../core.js';
import {can} from '../app.js';

const BACK = ['Quedó suave o sin sabor', 'Frío o mal preparado', 'No es lo que pidió', 'No le gustó', 'En mal estado', 'Se demoró mucho'];
const FIX = {barra: ['Más alcohol', 'Más hielo', 'Menos dulce', 'Cambiar el vaso'], cocina: ['Calentar', 'Más cocción', 'Agregar sal o aliño', 'Falta un ingrediente']};

/** l: {id, name, units, served, area, info}. `paid` decide si se devuelve dinero; `sale`, desde qué cobro. `top` es contenido propio de cada pantalla. */
export function returnSheet(l, {paid = false, sale, sub = '', top = '', actions = {}, done}) {
  const drop = paid ? can('cash') && can('void') : can('void'), where = l.area === 'barra' ? 'barra' : 'cocina', only = l.served ? null : false;
  const st = {qty: paid && l.units > 1 ? 1 : l.units, reason: '', how: only === false ? 'drop' : '', detail: '', restock: false, tip: true, method: ''};
  let quote = null, problem = '', turn = 0;
  const money_ = () => paid && st.how === 'drop', body = extra => ({...st, fix: st.how === 'fix', remake: st.how === 'remake', sale, ...extra});
  const pick = (v, ic, text) => html`<button data-do="how" data-v="${v}" class="${st.how === v ? 'on' : ''}" aria-pressed="${String(st.how === v)}">${icon(ic)} ${text}</button>`;
  const HINT = {fix: `Vuelve el mismo producto a ${where}, con prioridad. No se anula, no se cobra de nuevo ni cuenta como merma.`, remake: `Se prepara uno nuevo en ${where}, con prioridad. ${paid ? 'No se cobra otra vez.' : 'Se cobra una sola vez.'}`, drop: paid ? 'El cobro queda rebajado y la devolución, registrada con tu nombre.' : 'No se cobra. Si quiere otra cosa, agrégala después desde el buscador.', '': 'Elige una opción.'};
  const s = sheet({title: `${l.units} × ${l.name}`, ic: 'back', tag: html`<span class="pill ${paid ? 'green' : ''}">${paid ? 'Pagado' : 'Entregado'}</span>`, sub,
    body: () => html`${top}
      <div><h3 style="margin-bottom:8px">¿Por qué lo devuelve el cliente?</h3><div class="opt">${BACK.map(r => html`<button data-do="why" data-r="${r}" class="${st.reason === r ? 'on' : ''}" aria-pressed="${String(st.reason === r)}">${r}</button>`)}</div></div>
      ${l.units > 1 ? html`<div class="row between"><strong class="strong">Unidades que devuelve</strong><div class="step"><button data-do="q" data-n="-1" aria-label="Menos">${icon('minus')}</button><b>${st.qty}</b><button data-do="q" data-n="1" aria-label="Más">${icon('plus')}</button></div></div>` : ''}
      <div><h3 style="margin-bottom:8px">¿Qué hacemos?</h3><div class="opt">${l.served ? html`${pick('fix', 'edit', 'Arreglarlo')}${pick('remake', 'back', 'Prepararlo de nuevo')}` : ''}${drop ? pick('drop', paid ? 'cash' : 'x', paid ? 'Devolver el dinero' : 'Quitarlo de la cuenta') : ''}</div>
        <p class="small mute" style="margin-top:8px">${HINT[st.how]}${drop ? '' : paid ? ' Para devolver el dinero, pide a quien maneja la caja y puede anular.' : ' Para quitarlo de la cuenta, pide a un supervisor.'}</p></div>
      ${st.how === 'fix' ? html`<div class="stack" style="gap:8px"><h3>¿Qué hay que hacerle?</h3><div class="opt">${FIX[where].map(x => html`<button data-do="detail" data-v="${x}" class="${st.detail === x ? 'on' : ''}">${x}</button>`)}</div><input class="in" data-input="detail" value="${st.detail}" maxlength="110" placeholder="O escríbelo aquí" aria-label="Qué hay que hacerle"></div>` : ''}
      ${money_() ? problem ? html`<p class="note red">${icon('alert')}${problem}</p>` : quote ? html`${Object.keys(quote.options).length > 1 ? html`<div><h3 style="margin-bottom:8px">Devolver por</h3><div class="opt">${Object.entries(quote.options).map(([id, name]) => html`<button data-do="method" data-v="${id}" class="${(st.method || quote.methods[0]?.id) === id ? 'on' : ''}">${name}</button>`)}</div></div>` : ''}
        <div class="sum"><div><span>Producto</span><span class="num">${money(quote.amount)}</span></div>${quote.tip || !st.tip ? html`<div><span>Propina de este producto</span><span class="num">${money(quote.tip)}</span></div>` : ''}<div><strong class="strong">Se devuelve${quote.methods.length ? ` · ${quote.methods.map(m => quote.methods.length > 1 ? `${m.method} ${money(m.amount)}` : m.method).join(' + ')}` : ''}</strong><strong class="big num">${money(quote.amount + quote.tip)}</strong></div></div>
        ${quote.tip || !st.tip ? html`<label class="check"><input type="checkbox" data-change="tip" ${st.tip ? html`checked` : ''}><span class="grow">Devolver también su propina</span></label>` : ''}` : html`<p class="small mute">Calculando…</p>` : ''}
      ${l.served && st.how && st.how !== 'fix' ? html`<label class="check"><input type="checkbox" data-change="stock" ${st.restock ? html`checked` : ''}><span class="grow">Está intacto y vuelve a bodega<small>Ej. una bebida sin abrir. Si no lo marcas, queda como merma.</small></span></label>` : ''}`,
    foot: () => html`<button class="btn" data-do="_close">Volver</button><button class="btn pri" data-do="ok" ${st.reason && st.how && (st.how !== 'fix' || st.detail.trim()) && (!money_() || quote && !problem) ? '' : html`disabled`}>${money_() && quote ? `Devolver ${money(quote.amount + quote.tip)}` : st.how === 'fix' ? `Enviar a ${where}` : 'Registrar devolución'}</button>`,
    actions: () => ({...actions,
      q: el => { st.qty = Math.max(1, Math.min(l.units, st.qty + +el.dataset.n)); return ask(); }, why: el => { st.reason = el.dataset.r; s.draw(); }, how: el => { st.how = el.dataset.v; return ask(); }, detail: el => { st.detail = el.dataset.v ?? el.value; s.draw(); },
      method: el => { st.method = el.dataset.v; return ask(); }, tip: el => { st.tip = el.checked; return ask(); }, stock: el => { st.restock = el.checked; },
      ok: async () => {
        const r = await post(`lines/${l.id}/return`, body()); s.close(); await done(r);
        toast(st.how === 'fix' ? `Enviado a ${where} para arreglarlo: ${st.detail}` : st.how === 'remake' ? `Devolución registrada: ${where} lo prepara de nuevo` : !paid ? 'Devolución registrada: no se cobrará' : r.methods.length ? `Devuelve al cliente ${r.methods.map(m => `${money(m.amount)} (${m.method.toLowerCase()})`).join(' y ')}` : 'Devolución registrada');
      }})});
  /** El monto lo calcula el servidor con el cobro real: descuentos, puntos y pagos combinados. */
  async function ask() {
    const mine = ++turn; quote = null; problem = ''; s.draw();
    if (!money_()) return;
    try { const r = await post(`lines/${l.id}/return`, body({preview: true})); if (mine === turn) quote = r; } catch (e) { if (mine === turn) problem = e.message; }
    if (mine === turn) s.draw();
  }
  if (money_()) ask();
  return s;
}
