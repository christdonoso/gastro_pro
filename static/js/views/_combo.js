// Combos: un producto de la carta que junta otros por un precio fijo. Cada unidad se comanda y descuenta stock por separado.
import {block, confirmSheet, formBody, html, icon, money, num, post, readForm, sheet, toast, upload} from '../core.js';
import {cropPhoto, i18nFields, packI18n, unpackI18n} from './_producto.js';
import {searchAdd} from './_opciones.js';

const DAYS = [[0, 'Lu'], [1, 'Ma'], [2, 'Mi'], [3, 'Ju'], [4, 'Vi'], [5, 'Sá'], [6, 'Do']];
export const includes = r => r.combo.map(i => `${i.qty} × ${i.name}`).join(' + ');
export const schedule = r => r.days.length || r.start || r.end ? [r.days.length ? r.days.map(d => DAYS[d][1]).join(' ') : 'Todos los días', r.start || r.end ? `${r.start || 'apertura'} a ${r.end || 'cierre'}` : ''].filter(Boolean).join(' · ') : '';

/** `rows` son los productos con su costo. `combo` es la fila que se edita. */
export function comboSheet({menu, rows, combo: c, saved}) {
  const plain = rows.filter(r => !r.combo && r.active), find = id => rows.find(r => r.id === id);
  const items = (c?.combo || []).map(i => ({product: i.product, qty: i.qty}));
  const F = {
    main: [{name: 'name', label: 'Nombre en la carta', required: true, max: 120, place: 'Ej. 2 mojitos'}, {name: 'price', label: 'Precio del combo', type: 'money', required: true, half: true}, {name: 'category', label: 'Categoría', type: 'select', options: menu.categories, half: true}, {name: 'description', label: 'Descripción para la carta', type: 'textarea', max: 400, place: 'Lo que lee el cliente en el QR'}],
    when: [{name: 'days', label: 'Días', type: 'multi', options: DAYS, hint: 'Sin días marcados, todos.'}, {name: 'start', label: 'Desde', type: 'time', half: true}, {name: 'end', label: 'Hasta', type: 'time', half: true, hint: 'Sin horas, todo el día.'}],
    lang: i18nFields(true).slice(1),
  };
  const all = Object.values(F).flat(), d = {category: menu.categories[0].id, days: [], ...c, ...unpackI18n(c?.i18n)};
  let q = '', photo = null, preview = c?.image || '';
  const s = sheet({title: c ? c.name : 'Nuevo combo', ic: 'gift', wide: 'big', sub: 'Junta productos que ya están en tu carta por un solo precio.',
    body: () => { const apart = items.reduce((t, i) => t + (find(i.product)?.price || 0) * i.qty, 0), cost = items.reduce((t, i) => t + (find(i.product)?.cost || 0) * i.qty, 0), price = +d.price || 0, net = price / 1.19, bare = items.some(i => { const r = find(i.product); return !r?.has_recipe || r.missing_cost; });
      return html`<form class="cols" id="cf" data-submit="save"><div class="stack" style="gap:14px;min-width:0">
        ${block('plate', 'Qué incluye', 'Al venderlo, cada unidad llega a su propia estación y descuenta su receta', html`${items.length ? html`<div class="list">${items.map((i, n) => { const r = find(i.product); return html`<div data-key="i${i.product}"><span class="grow"><strong class="strong">${r?.name || 'Producto inactivo'}</strong><br><span class="small mute">${money(r?.price)} por separado</span></span><div class="step sm"><button type="button" data-do="less" data-n="${n}" aria-label="Uno menos">${icon(i.qty > 1 ? 'minus' : 'trash')}</button><b>${i.qty}</b><button type="button" data-do="plus" data-n="${n}" aria-label="Uno más">${icon('plus')}</button></div></div>`; })}</div>` : ''}${searchAdd(q, plain.filter(p => !items.some(i => i.product === p.id)), 'add', items.length ? 'Agregar otro producto' : 'Busca un producto, por ejemplo mojito', p => money(p.price))}`)}
        ${block('edit', 'Cómo se vende', '', formBody(F.main, d))}
        <details class="fs" ${c && schedule(c) ? html`open` : ''}><summary><i>${icon('clock')}</i><span class="grow">Días y horario<small>Déjalo vacío para venderlo siempre</small></span>${icon('chev')}</summary><div style="margin-top:16px">${formBody(F.when, d)}</div></details>
        <details class="fs"><summary><i>${icon('book')}</i><span class="grow">En inglés<small>Para la carta digital</small></span>${icon('chev')}</summary><div style="margin-top:16px">${formBody(F.lang, d)}</div></details></div>
      <aside><label class="shot ${preview ? '' : 'none'}">${preview ? html`<img src="${preview}" alt="">` : ''}<span>${preview ? 'Cambiar foto' : html`${icon('image')}<br>Agregar foto`}</span><input type="file" accept="image/jpeg,image/png,image/webp" hidden data-change="photo"></label>
        <div class="sum"><h3>Resumen</h3><div><span>Por separado</span><span class="num">${money(apart)}</span></div><div><span>Ahorro del cliente</span><span class="num ${price > apart && apart ? 'bad' : ''}">${price && apart ? money(apart - price) : '—'}</span></div><div><span>Costo</span><span class="num">${cost ? money(cost) : '—'}</span></div><div><strong class="strong">Margen por combo</strong><b class="num ${net - cost < 0 ? 'bad' : 'ok'}" style="font-size:18px">${price ? money(net - cost) : '—'}</b></div>${price > apart && apart ? html`<span class="small bad">El combo cuesta más que pedirlos por separado.</span>` : price && cost ? html`<span class="small mute">El costo es ${num(cost / net * 100, 0)}% del precio neto.</span>` : ''}${items.length && bare ? html`<span class="small warn">Falta la receta o el costo de algún producto: el margen real es menor.</span>` : ''}</div></aside></form>`; },
    foot: () => html`${c ? html`<button class="btn red slim" data-do="remove">${icon('trash')}Eliminar</button>` : ''}<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" form="cf" type="submit" id="cfb">${icon('check')}${c ? 'Guardar cambios' : 'Crear combo'}</button>`,
    actions: s => ({
      find: el => { q = el.value; s.draw(); }, less: el => { if (--items[el.dataset.n].qty < 1) items.splice(el.dataset.n, 1); s.draw(); }, plus: el => { items[el.dataset.n].qty = Math.min(20, items[el.dataset.n].qty + 1); s.draw(); },
      add: el => { items.push({product: +el.dataset.id, qty: items.length ? 1 : 2}); if (!c && items.length === 1) d.category = find(+el.dataset.id).category; q = ''; s.el.querySelector('[data-find]').value = ''; s.draw(); },
      photo: async el => { const f = el.files[0]; el.value = ''; const cut = f && await cropPhoto(f); if (!cut) return; photo = cut; preview = URL.createObjectURL(cut); s.draw(); },
      remove: async () => { if (!await confirmSheet(`¿Eliminar «${c.name}»?`, 'Sus productos siguen en la carta. Si ya se vendió, desactívalo desde la lista para conservar el historial.', 'Eliminar')) return; await post(`crud/product/${c.id}/delete`); s.close(); await saved(); },
      save: async form => {
        Object.assign(d, readForm(form, all));
        if (!items.length) throw new Error('Agrega los productos que incluye.');
        const b = s.el.querySelector('#cfb'); b.classList.add('busy');
        try { const out = await post('menu/combo', {...packI18n(d), items, id: c?.id, active: c ? c.active : true}); if (photo) { const f = new FormData(); f.append('image', photo, 'foto.jpg'); await upload(`menu/${out.id}/image`, f); } s.close(); toast(c ? 'Combo actualizado' : 'Combo creado'); await saved(); } finally { b.classList.remove('busy'); }
      }})});
  const keep = () => Object.assign(d, readForm(s.el.querySelector('form'), all));
  s.el.addEventListener('input', e => { if (e.target.name) { keep(); s.draw(); } });
  s.el.addEventListener('click', e => { const b = e.target.closest('[data-multi] button'); if (b) { b.classList.toggle('on'); keep(); } });
  s.el.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('input')) e.preventDefault(); });
}
