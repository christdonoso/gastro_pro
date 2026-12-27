import {$, html, plural, render} from '../core.js';
import {initial, place, poll, token} from './base.js';
let was = false;
function draw(d) {
  const ready = d.called && d.status === 'booked';
  if (ready && !was) navigator.vibrate?.([200, 100, 200]);
  was = ready;
  render($('#root'), html`<header class="hero"><h1>${place}</h1><p>${d.name}, mesa para ${plural(d.party, 'persona')}</p></header><section class="card stack" style="text-align:center;padding:30px">${ready ? html`<h1 class="ok">¡Tu mesa está lista!</h1><p>Acércate a la entrada.</p>` : d.status === 'booked' ? html`<span class="mute">Delante de ti</span><span class="big num" style="font-size:58px">${d.ahead}</span><p>${d.estimate == null ? 'Te avisaremos apenas haya una mesa.' : html`Espera estimada: <strong>${d.estimate} min</strong>`}</p><p class="small mute">Deja esta página abierta: se actualiza sola.</p>` : html`<h2>${{seated: '¡Buen provecho!', cancelled: 'Saliste de la fila', noshow: 'Tu turno pasó', done: 'Gracias por tu visita'}[d.status]}</h2>`}</section>`);
}
draw(initial);
poll(`/fila/${token}/estado`, draw, 8000);
