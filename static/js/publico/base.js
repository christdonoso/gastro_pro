import {$, request} from '../core.js';
export const token = document.body.dataset.token;
export const ctx = JSON.parse($('#ctx').textContent);
export const place = $('#name').content.textContent;
export const welcome = $('#welcome').content.textContent;
export const initial = JSON.parse($('#data').textContent);
/** Actualización lenta y solo con la página visible: no gasta batería ni datos del cliente. */
export function poll(url, use, every) {
  const tick = async () => { if (!document.hidden) try { use(await request(url)); } catch { /* reintenta */ } };
  setInterval(tick, every);
  document.addEventListener('visibilitychange', tick);
}
