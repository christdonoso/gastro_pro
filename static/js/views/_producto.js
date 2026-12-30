// Editor de producto: datos, precio, receta con costo en vivo, foto y carta en una sola ficha.
import {amount, block, formBody, get, html, icon, money, norm, num, post, readForm, sheet, toast, upload} from '../core.js';
import {ingredientForm} from './_compras.js';
import {groupSheet} from './_opciones.js';
import {varieties, varietySheet} from './_variedad.js';

const val = v => parseFloat(String(v ?? '').replace(',', '.')) || 0;
/** Filas de receta reutilizables (producto y preparación). `rows` se modifica en sitio. */
function recipeRows({rows, by, q, kinds}, own) {
  const sets = q ? Object.values(kinds || {}).filter(k => !rows.some(r => r.group === k.id) && norm(k.name + k.options.map(o => o.name)).includes(norm(q))).slice(0, 4) : [];
  const free = Object.values(by).filter(i => i.id !== own && !rows.some(r => r.ingredient === i.id)), hit = q ? free.filter(i => norm(i.name).includes(norm(q))).slice(0, 7) : [];
  return html`<label class="search">${icon('search')}<input class="in" data-input="find" data-find value="${q}" placeholder="Busca un insumo${kinds ? ', variedad' : ''} o preparación para agregarlo" aria-label="Buscar insumo"></label>
    ${q ? html`<div class="found">${sets.map(k => html`<button type="button" data-do="addKind" data-id="${k.id}">${icon('swap')}<span class="grow">${k.name} <span class="pill blue">Se elige al pedir</span><br><span class="small mute">${k.options.map(o => o.name).join(', ')}</span></span></button>`)}${hit.map(i => html`<button type="button" data-do="add" data-id="${i.id}">${icon('plus')}<span class="grow">${i.name}${i.is_prep ? html` <span class="pill violet">Preparación</span>` : ''}</span><span class="small mute">en ${i.unit}</span></button>`)}<button type="button" data-do="newItem" style="color:var(--brand-d)">${icon('box')}<span class="grow">Crear el insumo «${q}»</span></button>${kinds ? html`<button type="button" data-do="newKind" style="color:var(--brand-d)">${icon('swap')}<span class="grow">Crear la variedad «${q}»<br><span class="small mute">Si se elige al pedir, como el sabor de una lata</span></span></button>` : ''}</div>` : ''}
    ${rows.length ? html`<div class="grid-in" style="--cols:minmax(0,1fr) 128px 104px 84px 40px"><div class="gi-head"><span>Insumo</span><span>Cantidad</span><span>Merma</span><span class="right">Costo</span><span></span></div>${rows.map((r, n) => { const k = r.group && kinds[r.group], i = k || by[r.ingredient]; return html`<div class="gi-row" data-key="r${k ? 'v' : ''}${r.group || r.ingredient}"><div style="--m:5"><strong class="strong">${i?.name || 'Insumo inactivo'}</strong>${i?.is_prep ? html` <span class="pill violet">Preparación</span>` : ''}${k ? html` <span class="pill blue">Se elige al pedir</span>` : ''}${i && !(k ? allowed(r, k).every(o => o.cost) : i.cost) ? html`<br><span class="small warn">${k ? 'Alguna opción no tiene costo' : 'Sin costo todavía'}</span>` : ''}</div><button class="btn icon sm only-m" style="--m:1" data-do="del" data-n="${n}" aria-label="Quitar">${icon('trash')}</button>
      <span class="ins" style="--m:2"><input class="in" inputmode="decimal" data-input="row" data-n="${n}" data-f="quantity" value="${r.quantity}" aria-label="Cantidad" placeholder="0"><i>${i?.unit}</i></span><span class="ins" style="--m:2"><input class="in" inputmode="decimal" data-input="row" data-n="${n}" data-f="waste_pct" value="${+r.waste_pct || ''}" placeholder="0" aria-label="Merma de limpieza"><i>%</i></span><span class="num strong right" style="--m:2">${money(rowCost(r, {by, kinds}))}</span><button class="btn icon sm hide-m" data-do="del" data-n="${n}" aria-label="Quitar">${icon('trash')}</button>${k ? html`<div class="flavors"><span class="small mute">Se puede con</span>${k.options.map(o => { const on = !r.only.length || r.only.includes(o.id); return html`<button type="button" class="chip ${on ? 'on' : ''}" data-do="flavor" data-n="${n}" data-id="${o.id}" aria-pressed="${String(on)}">${on ? icon('check') : ''}${o.name}</button>`; })}</div>` : ''}</div>`; })}</div>` : ''}`;
}
const allowed = (r, k) => k.options.filter(o => !r.only.length || r.only.includes(o.id));
/** Costo unitario de una línea. En una variedad, el de la opción más cara. */
const unitCost = (r, st) => r.group ? Math.max(0, ...allowed(r, st.kinds[r.group]).map(o => o.cost)) : st.by[r.ingredient]?.cost || 0;
const rowCost = (r, st) => unitCost(r, st) * val(r.quantity) * (1 + val(r.waste_pct) / 100);
const total = st => st.rows.reduce((t, r) => t + rowCost(r, st), 0);
const clean = rows => rows.map(r => ({...r, quantity: String(r.quantity).replace(',', '.'), waste_pct: String(r.waste_pct || 0).replace(',', '.')}));
/** Acciones comunes del buscador y las filas. */
const rowActions = (st, s) => ({
  find: el => { st.q = el.value; s.draw(); }, add: el => st.add(+el.dataset.id, s), row: el => { st.rows[el.dataset.n][el.dataset.f] = el.value; s.draw(); }, del: el => { st.rows.splice(el.dataset.n, 1); s.draw(); },
  addKind: el => st.addKind(+el.dataset.id, s), newKind: () => varietySheet(null, {name: st.q, saved: async id => { st.kinds = Object.fromEntries((await varieties()).map(k => [k.id, k])); st.addKind(id, s); }}),
  flavor: el => { const r = st.rows[el.dataset.n], id = +el.dataset.id, every = st.kinds[r.group].options.map(o => o.id), on = r.only.length ? r.only : every, next = on.includes(id) ? on.filter(x => x !== id) : [...on, id]; if (!next.length) return toast('Deja al menos una opción.', true); r.only = next.length === every.length ? [] : next; s.draw(); },
  newItem: async () => { const stock = await get('stock'), meta = await get('purchasing/meta').catch(() => ({})); ingredientForm({...stock, ...meta}, null, async r => { st.by[r.id] = {id: r.id, name: r.name, unit: r.unit, is_prep: r.is_prep, cost: +r.cost}; st.add(r.id, s); }, {name: st.q}); },
});
const adder = (st, kind) => (id, s) => { st.rows.push(kind ? {group: id, only: [], quantity: st.kinds[id].unit === 'un' ? 1 : '', waste_pct: 0} : {ingredient: id, quantity: '', waste_pct: 0}); st.q = ''; const el = s.el.querySelector('[data-find]'); if (el) el.value = ''; s.draw(); s.el.querySelector(`[data-n="${st.rows.length - 1}"][data-f=quantity]`)?.focus(); };

/** Receta de una preparación propia (salsas, bases). */
export async function recipeSheet(kind, id, saved) {
  const r = await get(`recipe/${kind}/${id}`), st = {q: '', rows: r.rows.map(x => ({...x})), by: Object.fromEntries(r.ingredients.map(i => [i.id, i]))}; st.add = adder(st);
  sheet({title: `Receta de ${r.name}`, ic: 'book', wide: true, sub: `Cantidades para producir ${amount(r.yield, r.unit)}.`,
    body: () => html`${st.rows.length ? '' : html`<p class="note amber">Sin receta no se calcula el costo ni se descuentan los insumos al producir.</p>`}${recipeRows(st, id)}<div class="sum"><div style="align-items:baseline"><strong class="strong">Costo de ${amount(r.yield, r.unit)}</strong><b class="big num">${money(total(st))}</b></div></div>`,
    foot: html`<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" data-do="save">Guardar receta</button>`,
    actions: s => ({...rowActions(st, s), save: async () => { await post(`recipe/${kind}/${id}`, {rows: clean(st.rows)}); s.close(); toast('Receta guardada'); await saved(); }})});
}

/** Recorte de foto a 4:3 con arrastre y zoom; entrega un JPG liviano. */
export const cropPhoto = (file, ratio = 4 / 3, w = 1200) => new Promise((done, fail) => {
  const img = new Image(), url = URL.createObjectURL(file); let out = null;
  img.onerror = () => { URL.revokeObjectURL(url); fail(new Error('No se pudo leer la imagen. Usa JPG, PNG o WebP.')); };
  img.onload = () => {
    const h = Math.round(w / ratio), base = Math.max(w / img.width, h / img.height); let zoom = 1, x = 0, y = 0;
    const s = sheet({title: 'Ajustar foto', ic: 'image', sub: 'Arrastra para encuadrar y usa la barra para acercar.', body: html`<canvas class="crop" width="${w}" height="${h}" data-keep></canvas><label class="field"><span>Acercar</span><input type="range" min="1" max="4" step="0.02" value="1" data-input="zoom" style="width:100%"></label>`,
      foot: html`<button class="btn" data-do="_close">Cancelar</button><button class="btn pri" data-do="ok">Usar foto</button>`, onclose: () => { URL.revokeObjectURL(url); done(out); },
      actions: s => ({zoom: el => { zoom = +el.value; paint(); }, ok: async () => { out = await new Promise(r => s.el.querySelector('canvas').toBlob(r, 'image/jpeg', .86)); s.close(); }})});
    const c = s.el.querySelector('canvas'), g = c.getContext('2d');
    function paint() { const k = base * zoom, iw = img.width * k, ih = img.height * k; x = Math.min((iw - w) / 2, Math.max((w - iw) / 2, x)); y = Math.min((ih - h) / 2, Math.max((h - ih) / 2, y)); g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(img, (w - iw) / 2 + x, (h - ih) / 2 + y, iw, ih); }
    c.onpointerdown = e => c.setPointerCapture(e.pointerId); c.onpointermove = e => { if (!e.buttons) return; const k = w / c.clientWidth; x += e.movementX * k; y += e.movementY * k; paint(); };
    paint();
  };
  img.src = url;
});

/** Reduce una imagen sin recortarla. Conserva la transparencia de los PNG y WebP. */
export const shrinkPhoto = (file, max) => new Promise((done, fail) => {
  const img = new Image(), url = URL.createObjectURL(file);
  img.onerror = () => { URL.revokeObjectURL(url); fail(new Error('No se pudo leer la imagen. Usa JPG, PNG o WebP.')); };
  img.onload = () => {
    const k = Math.min(1, max / Math.max(img.width, img.height)), c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url); c.toBlob(done, file.type === 'image/jpeg' ? 'image/jpeg' : 'image/png', .88);
  };
  img.src = url;
});
/** Traducciones de un producto o categoría: el formulario usa `en_name`; se guarda como {en: {name}}. */
const TONGUES = [['en', 'inglés']];
export const i18nFields = full => [{section: 'En inglés', icon: 'book', hint: 'Para la carta digital', fold: true}, ...TONGUES.flatMap(([k, l]) => [{name: `${k}_name`, label: `Nombre en ${l}`, max: 120}, ...(full ? [{name: `${k}_description`, label: `Descripción en ${l}`, type: 'textarea', max: 400}] : [])])];
export const unpackI18n = v => Object.fromEntries(Object.entries(v || {}).flatMap(([k, o]) => Object.entries(o).map(([f, x]) => [`${k}_${f}`, x])));
export const packI18n = d => { const out = {...d, i18n: {}}; for (const [k] of TONGUES) for (const f of ['name', 'description']) { const v = out[`${k}_${f}`]; delete out[`${k}_${f}`]; if (v) (out.i18n[k] ||= {})[f] = v; } return out; };
export const TAG_NAMES = [['sin_gluten', 'Sin gluten'], ['sin_lactosa', 'Sin lactosa'], ['vegetariano', 'Vegetariano'], ['vegano', 'Vegano'], ['picante', 'Picante']];

export async function productSheet({menu, product: p, saved, category}) {
  const r = p ? await get(`recipe/product/${p.id}`) : {rows: [], ingredients: (await get('stock')).rows.filter(i => i.active)};
  const st = {q: '', rows: r.rows.map(x => ({...x})), by: Object.fromEntries(r.ingredients.map(i => [i.id, i])), kinds: Object.fromEntries((await varieties()).map(k => [k.id, k]))}; st.add = adder(st); st.addKind = adder(st, true);
  const plain = () => menu.groups.filter(g => !g.variety);
  const F = {
    main: [{name: 'name', label: 'Nombre', required: true, max: 120, place: 'Ej. Lomo a lo pobre'}, {name: 'price', label: 'Precio en carta (con IVA)', type: 'money', required: true, half: true}, {name: 'category', label: 'Categoría', type: 'select', options: menu.categories, half: true}, {name: 'description', label: 'Descripción para la carta', type: 'textarea', place: 'Lo que lee el cliente en el QR'}],
    prep: [{name: 'station', label: 'Se comanda a', type: 'select', options: menu.stations.map(s => [s.id, `${s.name} · monitor de ${s.area}`]), half: true}, {name: 'cook_minutes', label: 'Preparación', type: 'number', suf: 'min', half: true, hint: 'Define cuándo el monitor marca atraso.'}],
    ask: [{name: 'groups', label: 'Qué se pregunta al pedirlo', type: 'multi', options: plain()}],
    carta: [{name: 'tags', label: 'Etiquetas', type: 'multi', text: true, options: TAG_NAMES, hint: 'Se muestran en la carta digital y sirven para filtrarla.'}, {name: 'allergens', label: 'Alérgenos', place: 'Ej. gluten, lácteos', hint: 'El garzón los ve al comandar.'}],
    lang: i18nFields(true).slice(1),
    flags: [{name: 'active', label: 'Se vende', type: 'check', hint: 'Desmárcalo para retirarlo de la carta sin borrarlo.'}, {name: 'featured', label: 'Destacado', type: 'check', hint: 'Primero en la carta QR.'}, {name: 'track_stock', label: 'Controlar stock', type: 'check', hint: 'Se agota solo cuando falta un insumo.'}],
  };
  const all = Object.values(F).flat(), d = {active: true, track_stock: true, cook_minutes: 12, category: category || menu.categories[0].id, station: menu.stations[0]?.id, groups: [], tags: [], ...p, ...unpackI18n(p?.i18n)}; d.groups = d.groups.filter(id => plain().some(g => g.id === id));
  let photo = null, preview = p?.image || '', placed = !!p;
  /** La estación que ya usan los productos de esa categoría; así no hay que elegirla cada vez. */
  const usual = id => { const n = {}; for (const x of menu.products) if (x.category === +id && !x.combo) n[x.station] = (n[x.station] || 0) + 1; return Object.keys(n).sort((a, b) => n[b] - n[a])[0]; };
  if (!p) d.station = +usual(d.category) || d.station;
  const s = sheet({title: p ? p.name : 'Nuevo producto', ic: 'plate', wide: 'big', sub: p ? 'Los cambios se ven al instante en la carta y en el comandero.' : 'Con nombre, precio y categoría ya puedes venderlo. La receta calcula el costo y descuenta stock.',
    body: () => { const cost = total(st), net = val(d.price) / 1.19, pct = net ? cost / net * 100 : 0, bare = st.rows.some(x => !unitCost(x, st));
      return html`<form class="cols" id="pf" data-submit="save"><div class="stack" style="gap:14px;min-width:0">${block('edit', 'Lo esencial', '', html`${formBody(F.main, d)}${formBody(F.prep, d)}`)}
        ${block('book', 'Receta por porción', 'Lo que se descuenta de bodega cada vez que se vende', html`${recipeRows(st)}${st.rows.length ? '' : html`<p class="small mute">Puedes dejarla para después, pero no habrá costo ni control de stock.</p>`}`)}
        <details class="fs"><summary><i>${icon('list')}</i><span class="grow">Preguntas al pedir<small>${d.groups.length ? menu.groups.filter(g => d.groups.includes(g.id)).map(g => g.name).join(', ') : 'Término de la carne, agregados que se cobran aparte…'}</small></span>${icon('chev')}</summary><div class="stack" style="margin-top:16px;gap:12px">${plain().length ? formBody([{...F.ask[0], options: plain()}], d) : ''}<button type="button" class="btn sm" style="justify-self:start" data-do="ask">${icon('plus')}Crear una pregunta</button></div></details>
        <details class="fs"><summary><i>${icon('heart')}</i><span class="grow">Dietas y alérgenos<small>Vegano, sin gluten, picante…</small></span>${icon('chev')}</summary><div style="margin-top:16px">${formBody(F.carta, d)}</div></details>
        <details class="fs"><summary><i>${icon('book')}</i><span class="grow">En inglés<small>Para la carta digital</small></span>${icon('chev')}</summary><div style="margin-top:16px">${formBody(F.lang, d)}</div></details></div>
      <aside><label class="shot ${preview ? '' : 'none'}">${preview ? html`<img src="${preview}" alt="">` : ''}<span>${preview ? 'Cambiar foto' : html`${icon('image')}<br>Agregar foto`}</span><input type="file" accept="image/jpeg,image/png,image/webp" hidden data-change="photo"></label>
        <div class="sum"><h3>Costo y margen</h3><div><span>Precio neto</span><span class="num">${money(net)}</span></div><div><span>Costo de la receta</span><span class="num">${money(cost)}</span></div><div><strong class="strong">Margen por venta</strong><b class="num ${net - cost < 0 ? 'bad' : 'ok'}" style="font-size:18px">${money(net - cost)}</b></div>${st.rows.length && net ? html`<div class="meter"><i class="${pct > 45 ? 'bad' : pct > 35 ? 'warn' : ''}" style="width:${Math.min(100, pct)}%"></i></div><span class="small mute">El costo es ${num(pct)}% del precio neto.${pct > 35 ? ` Para llegar a 30%: ${money(Math.ceil(cost / .3 * 1.19 / 100) * 100)}.` : ''}</span>` : ''}${bare ? html`<span class="small warn">Hay insumos sin costo: el margen real es menor.</span>` : ''}</div>
        ${formBody(F.flags, d)}</aside></form>`; },
    foot: () => html`<button class="btn" data-do="_close">Cancelar</button>${p ? '' : html`<button class="btn" form="pf" type="submit" data-again>${icon('plus')}Crear y agregar otro</button>`}<button class="btn pri" form="pf" type="submit" id="pfb">${icon('check')}${p ? 'Guardar cambios' : 'Crear producto'}</button>`,
    actions: s => ({...rowActions(st, s), ask: () => groupSheet(null, menu.products.filter(x => x.id !== p?.id), async id => { menu.groups = (await get('menu')).groups; d.groups = [...d.groups, id]; s.draw(); }),
      photo: async el => { const f = el.files[0]; el.value = ''; if (!f) return; const blob = await cropPhoto(f); if (!blob) return; photo = blob; preview = URL.createObjectURL(blob); s.draw(); },
      save: async form => {
        Object.assign(d, readForm(form, all));
        const more = again; again = false;
        const b = s.el.querySelector('#pfb'); b.classList.add('busy');
        try {
          const bad = st.rows.find(x => val(x.quantity) <= 0); if (bad) throw new Error(`Falta la cantidad de ${(bad.group ? st.kinds[bad.group] : st.by[bad.ingredient])?.name} en la receta.`);
          const out = await post('crud/product', {...packI18n(d), cook_minutes: d.cook_minutes || 0, id: p?.id});
          if (st.rows.length || r.rows.length) await post(`recipe/product/${out.id}`, {rows: clean(st.rows)});
          if (photo) { const f = new FormData(); f.append('image', photo, 'foto.jpg'); await upload(`menu/${out.id}/image`, f); }
          s.close(); toast(p ? 'Producto actualizado' : `${d.name} ya está en la carta`); await saved(more ? +d.category : null);
        } finally { b.classList.remove('busy'); }
      }})});
  // Mantiene lo escrito al redibujar y actualiza el margen mientras se cambia el precio.
  let again = false;
  const keep = () => Object.assign(d, readForm(s.el.querySelector('form'), all));
  s.el.addEventListener('input', e => { if (!e.target.name) return; keep(); if (e.target.name === 'station') placed = true; if (e.target.name === 'category' && !placed && usual(d.category)) { d.station = +usual(d.category); s.el.querySelector('[name=station]').value = d.station; } s.draw(); });
  s.el.addEventListener('click', e => { again = !!e.target.closest('[data-again]') || again && !e.target.closest('#pfb'); });
  s.el.addEventListener('click', e => { const b = e.target.closest('[data-multi] button'); if (b) { b.classList.toggle('on'); keep(); } });
  s.el.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('input:not([type=submit])')) e.preventDefault(); });
  s.el.addEventListener('invalid', e => { const x = e.target.closest('details'); if (x) x.open = true; }, true);
}
