// Carta digital que abre el cliente con el QR. Dentro de Configuración también funciona como vista previa.
import {$, asksOf, bind, html, icon, money, norm, raw, render, request, send, toast} from '../core.js';
import {ctx, initial, place, poll, token} from './base.js';
import {applyStyle} from './_estilo.js';
import {LANGS, TAGS, lang, setLang, t, tagName, tr} from './_textos.js';

const root = $('#root'), base = token ? `/m/${token}` : '/carta', preview = parent !== window;
const store = {get: (s, k) => { try { return s.getItem(k); } catch { return null; } }, set: (s, k, v) => { try { s.setItem(k, v); } catch { /* sin almacenamiento */ } }};
let server = initial, draft = {}, d = initial, tab = null, q = '', tags = [], menu = '', opened = null, cart = [];

const line = (path, cls = 'i') => raw(`<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`);
const SHAPES = {
  filter: 'M4 4h16l-6 8v6l-4 2v-8z', globe: 'M12 21a9 9 0 100-18 9 9 0 000 18M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18', map: 'M9 4L3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14',
  instagram: 'M7 3h10a4 4 0 014 4v10a4 4 0 01-4 4H7a4 4 0 01-4-4V7a4 4 0 014-4zM12 16a4 4 0 100-8 4 4 0 000 8M17 7v.01', facebook: 'M14 21v-8h3l.5-4H14V7c0-1 .5-2 2-2h2V2h-3c-3 0-5 2-5 5v2H7v4h3v8z',
  tiktok: 'M14 3v11a4 4 0 11-4-4M14 3c0 3 2 5 5 5', whatsapp: 'M4 20l1.300-4A8 8 0 118 18.700zM9 8.500c0 4 2.500 6.500 6.500 6.500l1-2-2.500-1-1 1c-1.500-.700-2.500-1.700-3-3l1-1-1-2.500z',
};
const mark = name => line(SHAPES[name]);
const product = id => d.products.find(p => p.id === id), group = id => d.groups.find(g => g.id === id), option = id => d.groups.flatMap(g => g.options).find(o => o.id === id);
const chosen = i => (i.parts || [i]).flatMap(u => u.mods);
const unit = i => product(i.product).final + chosen(i).reduce((s, m) => s + option(m).price, 0), total = () => cart.reduce((s, i) => s + unit(i) * i.qty, 0);
const ordering = () => d.ordering && d.open;
/** Etiqueta de oferta: porcentaje si baja el precio; si no (2x1, combo), el nombre de la promoción. */
const offer = p => p.final < p.price ? `-${Math.round((1 - p.final / p.price) * 100)}%` : p.promo;
const price = p => html`<b class="price num">${money(p.final)}</b>${p.final < p.price ? html`<s class="num">${money(p.price)}</s>` : ''}`;
const marks = p => p.tags.length ? html`<span class="tags">${p.tags.map(k => html`<i title="${tagName(k)}">${line(TAGS[k][0])}</i>`)}</span>` : '';

function compose() {
  d = {...server, ...draft, style: {...server.style, ...draft.style}};
  setLang(store.get(localStorage, 'idioma') || 'es', d.style.langs);
  applyStyle(d.style, d.backdrop);
}
const sections = () => { const out = []; for (const c of d.categories) if (!out.includes(c.section)) out.push(c.section); return d.style.tabs ? out : ['']; };

/** Sabores que se eligen al pedir, a la vista en la carta. Los agotados van tachados. */
const flavors = p => { const g = p.combo ? null : asksOf(p, d.groups).find(g => g.variety); return g ? html`<span class="flav">${g.options.map(o => html`<i class="${o.out ? 'no' : ''}">${o.name}</i>`)}</span>` : ''; };

function dish(p, where = '') {
  const photo = p.image && d.style.dish !== 'simple';
  return html`<button class="dish ${photo ? '' : 'plain'} ${p.out ? 'out' : ''}" data-key="${where}${p.id}" data-do="open" data-id="${p.id}"><span class="dt"><strong>${tr(p)}</strong>${tr(p, 'description') ? html`<span class="desc">${tr(p, 'description')}</span>` : ''}${flavors(p)}${marks(p)}<span class="pr">${price(p)}</span></span>${photo ? html`<img src="${p.image}" alt="" loading="lazy">` : ''}${p.out ? html`<em class="off">${t('out')}</em>` : offer(p) ? html`<em class="off">${offer(p)}</em>` : ''}</button>`;
}
const dishes = list => html`<div class="dishes ${d.style.dish}">${list.map(p => dish(p, 'd'))}</div>`;

function category(c) {
  const list = d.products.filter(p => p.category === c.id), fold = d.style.menu === 'desplegable', on = !fold || opened.has(c.id), photo = c.image || list.find(p => p.image)?.image;
  const head = html`${photo ? html`<img src="${photo}" alt="" loading="lazy">` : ''}<h2>${tr(c)}</h2>`;
  return html`<section class="cat ${on ? 'on' : ''}" data-key="c${c.id}">${fold ? html`<button class="ch ${photo ? '' : 'bare'}" data-do="fold" data-id="${c.id}" aria-expanded="${String(on)}">${head}${icon('chev')}</button>` : html`<div class="ch ${photo ? '' : 'bare'}">${head}</div>`}${on ? dishes(list) : ''}</section>`;
}
/** Sin fotos de portada propias, se arma sola con las fotos de los destacados o de los primeros productos. */
function covers() {
  if (d.covers.length) return d.covers;
  const own = d.stars.map(product).filter(p => p?.image); return (own.length ? own : d.products.filter(p => p.image)).slice(0, 5).map(p => p.image);
}
const links = () => {
  const s = d.style, out = [['instagram', s.instagram && `https://www.instagram.com/${s.instagram}/`, 'Instagram'], ['facebook', s.facebook && `https://www.facebook.com/${s.facebook}`, 'Facebook'], ['tiktok', s.tiktok && `https://www.tiktok.com/@${s.tiktok}`, 'TikTok'], ['whatsapp', s.whatsapp && `https://wa.me/${s.whatsapp}`, 'WhatsApp'], ['globe', s.web, 'Web']].filter(l => l[1]);
  const spot = s.show_address && d.address;
  return html`${out.length ? html`<div class="social">${out.map(([k, url, label]) => html`<a href="${url}" target="_blank" rel="noopener" aria-label="${label}">${mark(k)}</a>`)}</div>` : ''}${spot ? html`<a class="spot" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${place}, ${d.address}`)}" target="_blank" rel="noopener" aria-label="${t('map')}: ${d.address}">${mark('map')}<span>${d.address}</span></a>` : ''}`;
};

function draw() {
  const s = d.style, tabs = sections(); if (!tabs.includes(tab)) tab = tabs[0];
  const mine = d.categories.filter(c => !s.tabs || c.section === tab);
  if (!opened) opened = new Set(s.first ? tabs.map(x => d.categories.find(c => !s.tabs || c.section === x)?.id) : []);
  const words = norm(q.trim()), usable = Object.keys(TAGS).filter(k => d.products.some(p => p.tags.includes(k))), active = tags.filter(k => usable.includes(k)), finding = words || active.length;
  const found = finding ? d.products.filter(p => active.every(k => p.tags.includes(k)) && (!words || norm(`${p.name} ${p.combo ? '' : asksOf(p, d.groups).filter(g => g.variety).flatMap(g => g.options).map(o => o.name).join(' ')} ${p.description} ${tr(p)} ${tr(p, 'description')} ${d.categories.find(c => c.id === p.category)?.name}`).includes(words))) : [];
  const shots = covers(), stars = s.stars ? d.stars.map(product).filter(Boolean) : [], ban = d.banner, langs = ['es', ...s.langs], title = d.headline || place;
  render(root, html`<header class="cab">${d.logo ? html`<img class="logo-c" src="${d.logo}" alt="${place}">` : html`<strong class="brand">${place}</strong>`}<span class="grow"></span>${ctx.table ? html`<span class="mesa-c">${t('table')} ${ctx.table}</span>` : ''}
      ${langs.length > 1 ? html`<div class="drop"><button class="lang" data-do="menu" data-v="lang" aria-expanded="${String(menu === 'lang')}" aria-label="${t('language')}">${mark('globe')}${lang.toUpperCase()}${icon('chev')}</button>${menu === 'lang' ? html`<div class="pop"><small>${t('language')}</small>${langs.map(l => html`<button data-do="lang" data-v="${l}" class="${l === lang ? 'on' : ''}">${LANGS[l]}${l === lang ? icon('check') : ''}</button>`)}</div>` : ''}</div>` : ''}</header>
    <div class="frame"><div class="top-c ${shots.length ? '' : 'noshot'}">${shots.length ? html`<div class="cover"><div class="slides" data-key="slides" data-auto>${shots.map((url, n) => html`<img data-key="s${url}" src="${url}" alt="" ${n ? raw('loading="lazy"') : ''}>`)}</div>${s.cover_text ? html`<div class="over"><h1>${title}</h1>${d.welcome ? html`<p>${d.welcome}</p>` : ''}</div>` : html`<h1 class="sr">${title}</h1>`}${shots.length > 1 ? html`<div class="dots">${shots.map((_, n) => html`<i data-key="p${n}" ${n ? '' : raw('class="on"')} data-keep></i>`)}</div>` : ''}</div>` : ''}
        <div class="info"><h1>${title}</h1><hr>${d.welcome ? html`<p>${d.welcome}</p>` : ''}<span class="grow"></span>${links()}</div></div>
      ${ban || stars.length ? html`<div class="strip">${ban ? html`<button class="ban" ${ban.product ? html`data-do="open" data-id="${ban.product}"` : raw('disabled')}>${icon('star')}<span class="grow"><strong>${ban.title || t('recommended')}</strong>${ban.text ? html`<span>${ban.text}</span>` : ''}</span>${ban.product ? icon('next') : ''}</button>` : ''}${stars.length ? html`<h2 class="sr">${t('recommended')}</h2><div class="slides tops ${stars.length > 1 ? '' : 'one'}" data-key="stars" data-auto>${stars.map(p => dish(p, 'r'))}</div>` : ''}</div>` : ''}
      ${tabs.length > 1 ? html`<nav class="tabs" role="tablist">${tabs.map(x => html`<button role="tab" data-do="tab" data-v="${x}" aria-selected="${String(x === tab && !finding)}">${x || t('other')}</button>`)}</nav>` : ''}
      <main class="list-c">${s.search || (s.filters && usable.length) ? html`<div class="find">${s.search ? html`<input type="search" data-input="q" value="${q}" placeholder="${t('search')}" aria-label="${t('search')}" enterkeyhint="search">` : html`<span class="grow"></span>`}${s.filters && usable.length ? html`<div class="drop"><button class="fil ${active.length ? 'on' : ''}" data-do="menu" data-v="tags" aria-expanded="${String(menu === 'tags')}" aria-label="${t('filters')}">${mark('filter')}${active.length ? html`<b>${active.length}</b>` : ''}</button>${menu === 'tags' ? html`<div class="pop">${usable.map(k => html`<button data-do="tag" data-v="${k}" class="${active.includes(k) ? 'on' : ''}" aria-pressed="${String(active.includes(k))}">${line(TAGS[k][0])}<span class="grow">${tagName(k)}</span>${active.includes(k) ? icon('check') : ''}</button>`)}${active.length ? html`<button data-do="clear">${icon('x')}${t('clear')}</button>` : ''}</div>` : ''}</div>` : ''}</div>` : ''}
        ${finding ? html`<section class="cat on found" data-key="found"><div class="ch bare"><h2>${t('results')} (${found.length})</h2></div>${found.length ? dishes(found) : html`<div class="none"><strong>${t('none')}</strong><span>${t('none2')}</span></div>`}</section>` : mine.map(category)}</main>
      <footer class="foot-c">${links()}<small>${place}</small></footer></div>
    ${token ? html`<div class="dock-c"><div>${cart.length ? html`<button class="cta grow" data-do="cart">${t('myOrder')} (${cart.reduce((n, i) => n + i.qty, 0)}) · ${money(total())}</button>` : html`${d.open ? s.call ? html`<button class="cta alt grow" data-do="call">${icon('bell')}${t('call')}</button>` : '' : html`<span class="grow hint">${t('arrive')}</span>`}${d.bill ? html`<a class="cta ${s.call ? '' : 'grow'}" href="${d.bill}">${icon('doc')}${t('bill')}</a>` : ''}`}</div></div>` : ''}`);
  root.classList.toggle('docked', !!token);
}

/** Hoja propia de la carta, con sus colores. */
function layer(cls, body, actions = {}, label = '') {
  const el = document.createElement('dialog'); el.className = `lay ${cls}`; if (label) el.setAttribute('aria-label', label);
  const api = {el, draw: () => render(el, body()), close: () => el.close()};
  bind(el, {_close: () => el.close(), ...actions(api)});
  el.addEventListener('click', e => { if (e.target === el) el.close(); });
  el.addEventListener('close', () => { el.remove(); if (history.state?.layer) history.back(); });
  api.draw(); document.body.append(el); el.showModal();
  if (!preview) history.pushState({layer: true}, ''); // el botón «atrás» del teléfono cierra la hoja, no la carta
  return api;
}
addEventListener('popstate', () => [...document.querySelectorAll('dialog.lay')].at(-1)?.close());

function open(p) {
  if (!p) return;
  const i = {product: p.id, qty: 1, mods: [], note: ''}, need = x => asksOf(x, d.groups);
  if (p.combo) i.parts = p.combo.flatMap(c => Array.from({length: c.qty}, () => ({product: c.product, name: tr(product(c.product) || c), groups: c.groups, only: c.only, no: c.no, mods: [], note: ''})));
  // En un combo, cada unidad responde sus propias preguntas.
  const asks = i.parts ? i.parts.flatMap((u, n) => need(u).map(g => ({g, u, n, title: `${u.name}${i.parts.filter(x => x.product === u.product).length > 1 ? ` ${i.parts.slice(0, n + 1).filter(x => x.product === u.product).length}` : ''}: ${g.name}`}))) : need(p).map(g => ({g, u: i, n: '', title: g.name})), can = () => ordering() && !p.out;
  layer('plate', () => html`<button class="round" data-do="_close" aria-label="${t('close')}">${icon('back')}</button><div class="scroll">${p.image ? html`<img class="big-c" src="${p.image}" alt="${tr(p)}">` : html`<div class="gap"></div>`}
      <div class="about">${p.out || offer(p) ? html`<em class="off">${p.out ? t('out') : offer(p)}</em>` : ''}<h2>${tr(p)}</h2><div class="pr">${price(p)}</div><hr>${tr(p, 'description') ? html`<p>${tr(p, 'description')}</p>` : ''}${p.combo ? html`<ul class="trae">${p.combo.map(c => html`<li><b>${c.qty}</b> ${tr(product(c.product) || c)}</li>`)}</ul>` : ''}
        ${can() ? '' : flavors(p)}${p.tags.length ? html`<div class="tagrow">${p.tags.map(k => html`<span>${line(TAGS[k][0])}${tagName(k)}</span>`)}</div>` : ''}${p.allergens ? html`<p class="warn-c">${icon('alert')}${t('contains')}: ${p.allergens}</p>` : ''}
        ${can() ? html`${asks.map(({g, u, n, title}) => html`<div class="grp"><h3>${title}${g.min ? html` <small>${t('choose')} ${g.min}</small>` : ''}</h3><div>${g.options.map(o => html`<button data-do="mod" data-n="${n}" data-g="${g.id}" data-id="${o.id}" class="${u.mods.includes(o.id) ? 'on' : ''}" aria-pressed="${String(u.mods.includes(o.id))}" ${o.out ? html`disabled` : ''}>${o.name}${o.out ? html` <small>${t('out')}</small>` : o.price ? ` +${money(o.price)}` : ''}</button>`)}</div></div>`)}<label class="grp"><h3>${t('note')}</h3><input data-input="note" maxlength="140" value="${i.note}" placeholder="${t('notePh')}"></label>` : ''}</div></div>
      ${can() ? html`<footer><div class="qty"><button data-do="qty" data-n="-1" aria-label="${t('less')}">${icon('minus')}</button><b class="num">${i.qty}</b><button data-do="qty" data-n="1" aria-label="${t('more')}">${icon('plus')}</button></div><button class="cta grow" data-do="ok" ${asks.some(({g, u}) => g.options.filter(o => u.mods.includes(o.id)).length < g.min) ? html`disabled` : ''}>${t('add')} · ${money(unit(i) * i.qty)}</button></footer>` : ''}`,
    x => ({mod: el => { const u = el.dataset.n === '' ? i : i.parts[el.dataset.n], g = group(+el.dataset.g), id = +el.dataset.id, on = u.mods.filter(m => g.options.some(o => o.id === m)); if (on.includes(id)) u.mods = u.mods.filter(m => m !== id); else { if (on.length >= g.max) u.mods = u.mods.filter(m => m !== on[0]); u.mods.push(id); } x.draw(); },
      note: el => { i.note = el.value; }, qty: el => { i.qty = Math.max(1, Math.min(20, i.qty + +el.dataset.n)); x.draw(); }, ok: () => { i.parts?.forEach(u => { u.note = i.note; }); cart.push(i); x.close(); draw(); toast(t('added')); }}), tr(p));
}
function showCart() {
  layer('plate cart', () => html`<button class="round" data-do="_close" aria-label="${t('close')}">${icon('back')}</button><div class="scroll"><div class="gap"></div><div class="about"><h2>${t('order')}</h2><p>${t('orderSub')}</p><div class="rows">${cart.map((i, n) => html`<div><b class="num">${i.qty}</b><span class="grow"><strong>${tr(product(i.product))}</strong><small>${[...chosen(i).map(m => option(m).name), i.note].filter(Boolean).join(' · ')}</small></span><span class="num">${money(unit(i) * i.qty)}</span><button data-do="del" data-n="${n}" aria-label="${t('remove')}">${icon('trash')}</button></div>`)}</div></div></div><footer><button class="cta grow" data-do="send">${icon('send')}${t('send')} · ${money(total())}</button></footer>`,
    x => ({del: el => { cart.splice(el.dataset.n, 1); cart.length ? x.draw() : x.close(); draw(); }, send: async () => { await send(`${base}/order`, {items: cart}); cart = []; x.close(); draw(); toast(t('sent')); }}), t('order'));
}
function showPopup(p) {
  const x = layer('notice', () => html`<button class="round" data-do="_close" aria-label="${t('close')}">${icon('x')}</button>${p.image ? html`<img src="${p.image}" alt="${p.title}">` : ''}${p.title || p.text || p.product ? html`<div class="about">${p.title ? html`<h2>${p.title}</h2>` : ''}${p.text ? html`<p>${p.text}</p>` : ''}${p.product ? html`<button class="cta" data-do="see">${t('see')}</button>` : ''}</div>` : ''}`,
    x => ({see: () => { const go = () => open(product(p.product)); if (preview) { x.close(); go(); } else { addEventListener('popstate', go, {once: true}); x.close(); } }}), p.title);
  return x;
}

bind(root, {
  q: el => { q = el.value; menu = ''; draw(); }, tab: el => { tab = el.dataset.v; q = ''; tags = []; draw(); }, open: el => open(product(+el.dataset.id)), menu: el => { menu = menu === el.dataset.v ? '' : el.dataset.v; draw(); },
  tag: el => { const k = el.dataset.v; tags = tags.includes(k) ? tags.filter(x => x !== k) : [...tags, k]; draw(); }, clear: () => { tags = []; menu = ''; draw(); },
  lang: el => { store.set(localStorage, 'idioma', el.dataset.v); menu = ''; compose(); draw(); }, fold: el => { const id = +el.dataset.id; opened.has(id) ? opened.delete(id) : opened.add(id); draw(); },
  call: async () => { await send(`${base}/call`); toast(t('called')); }, cart: showCart,
});
document.addEventListener('click', e => { if (menu && !e.target.closest('.drop')) { menu = ''; draw(); } });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && menu) { menu = ''; draw(); } });

// Carruseles: avanzan solos, salvo que la persona los esté tocando o haya pedido menos movimiento.
let touched = 0; const calm = matchMedia('(prefers-reduced-motion: reduce)');
for (const type of ['pointerdown', 'touchmove', 'wheel']) root.addEventListener(type, e => { if (e.target.closest('.slides')) touched = Date.now(); }, {passive: true});
const spot = el => Math.round(el.scrollLeft / (el.firstElementChild?.offsetWidth || 1));
root.addEventListener('scroll', e => { if (e.target.dataset?.key === 'slides') root.querySelectorAll('.dots i').forEach((x, n) => x.classList.toggle('on', n === spot(e.target))); }, true);
let beat = 0;
setInterval(() => {
  const every = d.style.seconds; if (!every || document.hidden || calm.matches || Date.now() - touched < 8000 || document.querySelector('dialog[open]') || ++beat % every) return;
  root.querySelectorAll('[data-auto]').forEach(el => { const n = el.children.length; if (n > 1) { const next = el.scrollLeft + el.clientWidth >= el.scrollWidth - 4 ? 0 : spot(el) + 1; el.scrollTo({left: el.children[next % n].offsetLeft - el.children[0].offsetLeft, behavior: 'smooth'}); } });
}, 1000);

compose(); draw();
if (preview) {
  document.documentElement.classList.add('vista');
  // Vista previa: Configuración envía los cambios sin guardar.
  addEventListener('message', async e => {
    if (e.origin !== location.origin || e.data?.type !== 'carta') return;
    if (e.data.refresh) server = await request(`${base}/estado`);
    const before = d.style.first; draft = e.data.draft || {}; compose(); if (before !== d.style.first) opened = null; draw();
    document.querySelectorAll('dialog.lay').forEach(x => x.close()); if (e.data.popup) showPopup(e.data.popup);
  });
  parent.postMessage({type: 'carta-lista'}, location.origin);
} else {
  if (d.popup && store.get(sessionStorage, 'aviso') !== d.popup.key) { store.set(sessionStorage, 'aviso', d.popup.key); showPopup(d.popup); }
  poll(`${base}/estado`, r => { server = r; compose(); const n = cart.length; cart = cart.filter(i => d.products.some(p => p.id === i.product && !p.out)); if (cart.length < n) toast(t('gone'), true); draw(); }, 20000);
}
