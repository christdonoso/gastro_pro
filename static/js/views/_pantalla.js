// Pantalla completa de un monitor: solo queda el monitor, con «Volver» arriba a la izquierda. Esc hace lo mismo.
import {html, icon} from '../core.js';

const on = () => document.body.classList.contains('mono');
export const back = () => on() ? html`<button class="btn sm" data-do="full" title="Salir de pantalla completa (Esc)">${icon('back')}Volver</button><strong class="mono-t">${document.title}</strong>` : '';
export const full = () => on() ? '' : html`<button class="btn sm" data-do="full" aria-label="Pantalla completa" title="Ocultar el menú y dejar solo esta pantalla">${icon('full')}<span class="hide-m">Pantalla completa</span></button>`;
export const fullActions = draw => ({
  full: async () => {
    const enter = document.body.classList.toggle('mono');
    draw();
    try { enter ? await document.documentElement.requestFullscreen?.() : document.fullscreenElement && await document.exitFullscreen(); } catch { /* sin permiso del navegador: igual queda sin menús */ }
    draw(); // el plano se ajusta al ancho nuevo
  },
});
export function mountFull(draw) {
  const leave = () => { if (on()) { document.body.classList.remove('mono'); draw(); } };
  const change = () => document.fullscreenElement ? draw() : leave();
  const key = e => { if (e.key === 'Escape' && !e.defaultPrevented && !document.fullscreenElement && !document.querySelector('dialog[open]')) leave(); };
  document.addEventListener('fullscreenchange', change); document.addEventListener('keydown', key);
  return () => { document.removeEventListener('fullscreenchange', change); document.removeEventListener('keydown', key); document.body.classList.remove('mono'); if (document.fullscreenElement) document.exitFullscreen(); };
}
