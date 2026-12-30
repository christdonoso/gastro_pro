// Variedades: insumos intercambiables que se eligen al pedir, como los sabores de una lata. Cada opción descuenta su propio insumo.
import {amount, block, confirmSheet, get, html, icon, money, opts, post, sheet, toast} from '../core.js';

const UNITS = [['un', 'Unidades'], ['ml', 'Mililitros'], ['g', 'Gramos']], BULK = {un: 'por unidad', ml: 'por litro', g: 'por kilo'};
export const varieties = () => get('menu/varieties').then(r => r.rows);
const digits = v => +String(v ?? '').replace(/\D/g, '') || 0;

/** `v` es la variedad que se edita. `categories` permite además venderla sola en la carta. `saved(id)` recibe la guardada. */
export async function varietySheet(v, {categories = [], saved, name = ''}) {
  const items = (await get('stock')).rows.filter(i => i.active);
  const blank = () => ({name: '', price: '', ingredient: '', cost: '', stock: ''});
  const d = {name: v?.name || name, unit: v?.unit || 'un', options: v ? v.options.map(o => ({...o})) : [blank(), blank(), blank()]};
  const sell = {on: !v && !!categories.length, name: '', price: '', category: categories[0]?.id, quantity: ''}, alone = categories.length && !v?.products.length;
  const row = (o, n) => {
    const i = items.find(x => x.id === +o.ingredient), used = d.options.filter(x => x !== o).map(x => +x.ingredient);
    return html`<div class="gi-row" data-key="o${n}"><input class="in" style="--m:5" data-input="o" data-n="${n}" data-f="name" value="${o.name}" maxlength="60" placeholder="${['Ej. Coca-Cola', 'Ej. Fanta', 'Ej. Sprite'][n] || 'Otra opción'}" aria-label="Opción"><button type="button" class="btn icon sm only-m" style="--m:1" data-do="del" data-n="${n}" aria-label="Quitar">${icon('trash')}</button>
      <select class="in" style="--m:6" data-change="item" data-n="${n}" aria-label="Insumo de bodega">${opts(items.filter(x => x.unit === d.unit && !used.includes(x.id)), o.ingredient, 'Crear en bodega')}</select>
      ${i ? html`<span class="small" style="--m:4"><strong class="strong num">${amount(i.stock, i.unit)}</strong> <span class="mute">en bodega</span><br>${i.cost ? html`<span class="mute num">${money(i.cost * (d.unit === 'un' ? 1 : 1000))} ${BULK[d.unit]}</span>` : html`<span class="warn">Sin costo todavía</span>`}</span>`
      : html`<span class="pair" style="--m:4"><input class="in" inputmode="decimal" data-input="o" data-n="${n}" data-f="stock" value="${o.stock}" placeholder="Stock" aria-label="Stock que tienes"><input class="in" inputmode="numeric" data-input="o" data-n="${n}" data-f="cost" value="${o.cost}" placeholder="Costo" aria-label="Costo neto ${BULK[d.unit]}"></span>`}
      <input class="in" style="--m:2" inputmode="numeric" data-input="o" data-n="${n}" data-f="price" value="${o.price || ''}" placeholder="+ $0" aria-label="Precio extra"><button type="button" class="btn icon sm hide-m" data-do="del" data-n="${n}" aria-label="Quitar">${icon('trash')}</button></div>`;
  };
  sheet({title: v ? v.name : 'Nueva variedad', ic: 'swap', wide: true, sub: 'Se elige al pedir y se descuenta de bodega solo lo elegido.',
    body: () => html`<div class="grid" style="--min:240px"><label class="field"><span>¿Cómo se llama?<b class="req">*</b></span><input class="in" data-input="f" data-f="name" value="${d.name}" maxlength="60" placeholder="Ej. Lata 220 cc"></label>
        ${v ? '' : html`<div class="field" style="--w:3"><span>Se mide en</span><div class="seg" role="group">${UNITS.map(([k, l]) => html`<button type="button" data-do="unit" data-v="${k}" class="${k === d.unit ? 'on' : ''}" aria-pressed="${String(k === d.unit)}">${l}</button>`)}</div></div>`}</div>
      <div class="grid-in" style="--cols:minmax(0,1.1fr) minmax(0,1.2fr) 200px 96px 40px"><div class="gi-head"><span>Opción</span><span>Insumo que descuenta</span><span>Stock y costo ${BULK[d.unit]}</span><span>Precio extra</span><span></span></div>${d.options.map(row)}</div>
      <div class="row wrap between"><button type="button" class="btn sm" data-do="add">${icon('plus')}Otra opción</button><span class="small mute">Lo que elijas crear queda en Bodega como «${d.options.find(o => o.name.trim())?.name || 'Coca-Cola'} ${d.name ? d.name[0].toLowerCase() + d.name.slice(1) : 'lata 220 cc'}».</span></div>
      ${alone ? block('book', 'Venderla sola en la carta', 'Crea el producto; las recetas la pueden usar igual', html`<label class="check sw"><span class="grow">Agregar a la carta<small>El cliente ve las opciones y elige una.</small></span><input type="checkbox" data-change="sell" ${sell.on ? html`checked` : ''}></label>${sell.on ? html`<div class="fg"><label class="field"><span>Nombre en la carta</span><input class="in" data-input="s" data-f="name" value="${sell.name}" maxlength="120" placeholder="${d.name || 'Ej. Bebida en lata'}"></label><label class="field" style="--w:3"><span>Precio en carta (con IVA)<b class="req">*</b></span><input class="in" inputmode="numeric" data-input="s" data-f="price" value="${sell.price}" placeholder="$0"></label><label class="field" style="--w:3"><span>Categoría</span><select class="in" data-change="s" data-f="category">${opts(categories, sell.category)}</select></label>${d.unit === 'un' ? '' : html`<label class="field" style="--w:3"><span>Cantidad por porción (${d.unit})</span><input class="in" inputmode="decimal" data-input="s" data-f="quantity" value="${sell.quantity}" placeholder="0"></label>`}</div>` : ''}`) : ''}`,
    foot: html`${v ? html`<button class="btn red slim" data-do="remove">${icon('trash')}Eliminar</button>` : ''}<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" data-do="save">${icon('check')}${v ? 'Guardar cambios' : 'Crear variedad'}</button>`,
    actions: x => ({
      f: el => { d[el.dataset.f] = el.value; x.draw(); }, o: el => { d.options[el.dataset.n][el.dataset.f] = el.value; if (el.dataset.f === 'name') x.draw(); }, s: el => { sell[el.dataset.f] = el.value; },
      unit: el => { d.unit = el.dataset.v; d.options.forEach(o => { o.ingredient = ''; }); x.draw(); }, sell: el => { sell.on = el.checked; x.draw(); },
      item: el => { const o = d.options[el.dataset.n]; o.ingredient = +el.value || ''; if (!o.name.trim() && o.ingredient) o.name = items.find(i => i.id === o.ingredient).name; x.draw(); },
      add: () => { d.options.push(blank()); x.draw(); x.el.querySelector(`[data-n="${d.options.length - 1}"][data-f=name]`)?.focus(); }, del: el => { d.options.splice(el.dataset.n, 1); if (!d.options.length) d.options.push(blank()); x.draw(); },
      remove: async () => { if (!await confirmSheet(`¿Eliminar «${v.name}»?`, 'Sus insumos siguen en bodega con su stock.', 'Eliminar')) return; await post(`crud/group/${v.id}/delete`); x.close(); toast('Variedad eliminada'); await saved(null); },
      save: async () => {
        const options = d.options.filter(o => o.name.trim()).map(o => ({id: o.id, name: o.name, price: digits(o.price), ingredient: o.ingredient || null, stock: String(o.stock || '').replace(',', '.'), cost: digits(o.cost)}));
        if (!d.name.trim()) throw new Error('Escribe cómo se llama, por ejemplo «Lata 220 cc».');
        if (!options.length) throw new Error('Escribe al menos una opción.');
        if (alone && sell.on && !digits(sell.price)) throw new Error('Falta el precio en la carta. Si no se vende sola, desmarca «Agregar a la carta».');
        const r = await post('menu/varieties', {id: v?.id, name: d.name, unit: d.unit, options, ...(alone && sell.on ? {sell: {...sell, price: digits(sell.price), quantity: String(sell.quantity).replace(',', '.')}} : {})});
        x.close(); toast(v ? 'Variedad actualizada' : 'Variedad creada'); await saved(r.id);
      }})});
}
