import {$, bind, day, html, icon, money, plural, render, send, time, toast} from '../core.js';
import {initial, place, poll, token} from './base.js';

let d = initial, rating = 0, service = 0, comment = '', phone = '', joining = false;
const root = $('#root'), seat = new URLSearchParams(location.search).get('cuenta'), link = a => `/c/${token}/${a}${seat == null ? '' : `?cuenta=${encodeURIComponent(seat)}`}`, go = (a, data) => send(link(a), data).then(r => { d = r; draw(); return r; });
const row = (l, v, cls = '') => html`<div class="row between ${cls}"><span>${l}</span><span class="num">${v}</span></div>`;

const signup = done => html`<form class="stack" data-submit="register"><label class="field"><span>Nombre</span><input class="in" name="name" autocomplete="name" required maxlength="80"></label>
    <label class="field"><span>Fecha de nacimiento</span><input class="in" name="birthday" type="date" autocomplete="bday"></label>
    <label class="field"><span>Correo</span><input class="in" name="email" type="email" autocomplete="email" maxlength="254" placeholder="nombre@correo.cl"></label>
    <label class="check"><input type="checkbox" name="marketing"><span>Quiero recibir promociones</span></label><button class="btn pri">${done}</button>
    <small class="mute">Solo el nombre es obligatorio. Usamos tus datos para tus puntos y, si lo aceptas, para enviarte promociones.</small></form>`;

/** Puntos: el celular muestra el saldo si ya existe, o abre el registro si es nuevo. */
function points() {
  const m = d.member, gain = d.will_earn;
  if (!m && d.covered) return html`<section class="note">${icon('heart')}<span>Los puntos de esta cuenta se sumaron al cliente registrado en la mesa.</span></section>`;
  if (!m && (!d.joinable || !d.lines.length)) return '';
  if (!m) return html`<section class="card stack pts"><div class="row"><span class="avatar">${icon('heart')}</span><div class="grow"><h2>${joining ? 'Crea tu cuenta de puntos' : 'Tus puntos'}</h2><span class="small mute">${joining ? `Aún no tenemos registrado el ${phone}.` : `Ingresa tu celular para ver tu saldo${gain ? ` y sumar ${money(gain)} con esta visita` : ''}.`}</span></div></div>
    ${joining ? html`${signup(gain ? `Registrarme y sumar ${money(gain)}` : 'Registrarme')}<button class="btn sm" data-do="retry">${icon('back')}Usar otro número</button>`
      : html`<form class="row" data-submit="join"><input class="in grow" name="phone" type="tel" placeholder="9 1234 5678" aria-label="Tu celular" autocomplete="tel" required><button class="btn pri">Consultar</button></form>`}</section>`;
  const can = !d.closed && m.points > 0 && d.due > 0, most = Math.min(m.points, d.due);
  return html`<section class="card stack pts"><div class="row"><span class="avatar">${icon('heart')}</span><div class="grow"><h2>${m.name ? `Hola, ${m.name}` : 'Tus puntos'}</h2><span class="small mute">1 punto equivale a $1</span></div><div class="right"><span class="small mute">Tienes</span><div class="big num" style="font-size:24px">${money(m.points)}</div></div></div>
    ${d.closed ? d.earned ? html`<div class="note green">${icon('check')}<strong>Sumaste ${money(d.earned)} con esta visita</strong></div>` : '' : gain ? html`<div class="note green">${icon('plus')}<strong>Sumarás ${money(gain)} al pagar</strong></div>` : ''}
    ${can ? html`<div><h3 style="margin-bottom:8px">¿Qué quieres hacer con tu saldo?</h3><div class="opt two"><button data-do="redeem" data-v="1" class="${m.redeem ? 'on' : ''}" aria-pressed="${m.redeem}">Usar ${money(most)} ahora</button><button data-do="redeem" data-v="" class="${m.redeem ? '' : 'on'}" aria-pressed="${!m.redeem}">Seguir acumulando</button></div></div>${m.redeem ? html`<p class="small mute">Ya descontamos ${money(m.use)} del total. Quien te cobre confirmará que el número es tuyo.</p>` : ''}` : !d.closed && !m.points ? html`<p class="small mute">Aún no tienes saldo para usar. Lo que sumes hoy queda disponible para tu próxima visita.</p>` : ''}
    ${m.nameless ? html`<details><summary class="strong" style="cursor:pointer;min-height:32px">Completar mi registro</summary><div style="margin-top:12px">${signup('Guardar')}</div></details>` : ''}
    ${m.leave ? html`<button class="btn sm" data-do="leave">No soy yo: usar otro número</button>` : ''}</section>`;
}
const google = () => d.review_url ? html`<a class="btn full" data-do="google" href="${d.review_url}" target="_blank" rel="noopener">${icon('star')}Dejar una reseña en Google</a><small class="mute" style="text-align:center">Es pública y ahí eliges tus estrellas.</small>` : '';
function opinion() {
  if (!d.lines.length) return '';
  if (d.survey) return html`<section class="card stack"><div class="note green">${icon('check')}<strong>Recibimos tu opinión. ¡Muchas gracias!</strong></div>${google()}</section>`;
  return html`<section class="card stack"><div style="text-align:center"><h2>¿Cómo estuvo el servicio?</h2><span class="small mute">Tu evaluación es privada: la lee el equipo del local${d.waiter ? `. ${d.waiter} la verá solo cuando la cuenta esté pagada` : ''}.</span></div><div class="rate" role="group" aria-label="Nota de 1 a 5">${[1, 2, 3, 4, 5].map(n => html`<button data-do="rate" data-n="${n}" class="${n <= rating ? 'on' : ''}" aria-label="${n} de 5">★</button>`)}</div>${rating ? html`${d.waiter ? html`<div style="text-align:center"><h3>¿Y la atención de ${d.waiter}?</h3><span class="small mute">Opcional</span></div><div class="rate sm" role="group" aria-label="Nota de la atención de 1 a 5">${[1, 2, 3, 4, 5].map(n => html`<button data-do="serve" data-n="${n}" class="${n <= service ? 'on' : ''}" aria-label="${n} de 5">★</button>`)}</div>` : ''}<label class="field"><span>${Math.min(rating, service || 5) <= 3 ? '¿Qué podemos mejorar?' : '¿Qué fue lo mejor?'}</span><textarea class="in" data-input="comment" maxlength="500" placeholder="Opcional">${comment}</textarea></label><button class="btn pri" data-do="survey">Enviar al local</button>` : ''}${google()}</section>`;
}

function draw() {
  render(root, html`<header class="hero"><h1>${d.closed ? '¡Gracias por tu visita!' : 'Tu cuenta'}</h1><p>${place} · ${d.title}</p>${d.address ? html`<p>${d.address}</p>` : ''}</header>
  <section class="card stack"><div class="row wrap small mute" style="gap:6px 16px"><span>${day(d.opened_at)}, ${time(d.opened_at)}</span><span>${plural(d.guests, 'persona')}</span>${d.waiter ? html`<span>Te atiende ${d.waiter}</span>` : ''}</div>
    <div class="list">${d.lines.map(l => html`<div><b class="num strong">${l.qty}</b><span class="grow"><span class="strong">${l.name}</span>${l.mods || l.promo ? html`<br><span class="small mute">${[l.mods, l.promo].filter(Boolean).join(' · ')}</span>` : ''}</span>${l.paid && !d.closed ? html`<span class="pill green">Pagado</span>` : ''}<span class="num">${l.net < l.gross ? html`<s class="small mute">${money(l.gross)}</s> ` : ''}${money(l.net)}</span></div>`)}</div>
    <div class="stack" style="gap:7px">${row('Subtotal', money(d.gross))}${d.discount ? row('Descuentos', '−' + money(d.discount), 'ok strong') : ''}
    ${d.closed ? html`${d.paid_discount ? row('Cupones y puntos', '−' + money(d.paid_discount), 'ok strong') : ''}${d.paid_tip ? row('Propina', money(d.paid_tip)) : ''}<div class="row between"><strong class="strong">Total pagado</strong><span class="big num">${money(d.paid_total)}</span></div>`
    : html`${d.due < d.net ? html`${row('Ya pagado', '−' + money(d.net - d.due))}${row('Falta por pagar', money(d.due), 'strong')}` : ''}${d.tip_rate ? row(`Propina sugerida (${d.tip_rate}%)`, money(d.tip)) : ''}${d.member?.use ? row('Tus puntos', '−' + money(d.member.use), 'ok strong') : ''}<div class="row between"><strong class="strong">Total${d.tip_rate ? ' con propina' : ''}</strong><span class="big num">${money(d.total)}</span></div>${d.guests > 1 && d.total ? html`<div class="row between small mute"><span>Si dividen entre ${d.guests}</span><span class="num">${money(d.total / d.guests)} cada uno</span></div>` : ''}${d.tip_rate ? html`<small class="mute">La propina es voluntaria: puedes cambiarla o quitarla al pagar.</small>` : ''}`}</div>
    ${d.accounts.length > 1 ? html`<div><h3 style="margin-bottom:6px">Por cuenta, sin propina</h3>${d.accounts.map(a => row(a.name, money(a.total)))}</div>` : ''}
    <a class="btn full" href="${link('cuenta.pdf')}">${icon('down')}Descargar PDF</a></section>
  ${points()}${opinion()}`);
}
bind(root, {
  rate: el => { rating = +el.dataset.n; draw(); }, comment: el => { comment = el.value; }, survey: () => go('survey', {rating, service, comment}),
  serve: el => { service = +el.dataset.n; draw(); },
  /** El comentario ya escrito se copia, para no redactarlo dos veces. El enlace se abre igual. */
  google: () => { if (comment.trim()) navigator.clipboard?.writeText(comment.trim()).then(() => toast('Copiamos tu comentario: pégalo en Google'), () => {}); },
  join: async f => { phone = new FormData(f).get('phone').trim(); const r = await go('join', {phone}); joining = !!r.unknown; if (joining) { draw(); root.querySelector('[name=name]')?.focus(); } },
  retry: () => { joining = false; draw(); },
  register: async f => { const x = new FormData(f); await go('register', {phone: joining ? phone : '', name: x.get('name'), birthday: x.get('birthday'), email: x.get('email'), marketing: x.has('marketing')}); joining = false; draw(); toast('¡Listo! Ya estás registrado'); },
  redeem: el => go('redeem', {on: !!el.dataset.v}), leave: async () => { await go('leave', {}); joining = false; draw(); },
});
draw();
poll(link('estado'), r => { d = r; draw(); }, 6000);
