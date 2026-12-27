// Sonido de este equipo: el mismo panel en los monitores y en Configuración.
import {html, icon, opts, sheet, toast} from '../core.js';
import {audio, play, prefs, setPrefs, unlock} from '../sound.js';

const KINDS = [['incoming', 'Llega una comanda', 'También cuando un cliente llama o pide por QR'], ['started', 'Empieza la preparación', ''], ['ready', 'Quedó lista', 'Avisa al salón que hay algo por retirar'], ['dispatched', 'Se entregó en la mesa', ''], ['cancelled', 'Se anuló un producto', 'Suena en cocina y barra']];
export const soundPanel = () => html`<div class="stack" style="gap:12px">
    ${audio.blocked ? html`<div class="note amber">${icon('volume')}El navegador activa el sonido con el primer toque en la página.</div>` : ''}
    <label class="check sw"><span class="grow">Sonido en este equipo</span><input type="checkbox" data-change="sndOn" ${prefs.on ? html`checked` : ''}></label>
    <label class="field"><span>Volumen <b class="num" id="vol">${prefs.volume}%</b></span><input type="range" min="10" max="100" step="5" value="${prefs.volume}" data-input="sndVol" data-change="sndTry" style="width:100%;height:36px;accent-color:var(--brand)"></label>
    <div class="list">${KINDS.map(([k, l, h]) => html`<div><label class="row grow" style="gap:12px;cursor:pointer"><input type="checkbox" data-change="sndKind" data-k="${k}" ${prefs[k] ? html`checked` : ''} style="flex:none;width:20px;height:20px;accent-color:var(--brand)"><span><strong class="strong">${l}</strong>${h ? html`<br><span class="small mute">${h}</span>` : ''}</span></label><button type="button" class="btn sm" data-do="sndTest" data-k="${k}">${icon('play')}Probar</button></div>`)}</div>
    <label class="field"><span>Repetir el aviso mientras haya algo pendiente</span><select class="in" data-change="sndRepeat">${opts([[0, 'No repetir'], [15, 'Cada 15 segundos'], [30, 'Cada 30 segundos'], [60, 'Cada minuto'], [120, 'Cada 2 minutos']], prefs.repeat)}</select><small>En cocina y barra: comandas sin empezar y anulaciones sin confirmar. En el Monitor de salón: productos listos sin retirar.</small></label></div>`;
export const soundActions = draw => ({
  sndOn: async el => { setPrefs({on: el.checked}); if (prefs.on) { await unlock(); play('ready'); } draw(); },
  sndVol: el => { setPrefs({volume: +el.value}); document.querySelectorAll('#vol').forEach(b => { b.textContent = `${prefs.volume}%`; }); },
  sndTry: async () => { await unlock(); play('ready', true); },
  sndKind: el => { setPrefs({[el.dataset.k]: el.checked}); }, sndRepeat: el => { setPrefs({repeat: +el.value}); toast('Aviso guardado en este equipo'); },
  sndTest: async el => { await unlock(); play(el.dataset.k, true); if (audio.blocked) toast('El navegador no permitió el sonido. Toca la página y prueba otra vez.'); },
});
export const soundSheet = () => sheet({title: 'Sonido de este equipo', ic: 'volume', sub: 'Se guarda solo en esta pantalla.', body: soundPanel, foot: html`<button class="btn pri" data-do="_close">Listo</button>`, actions: s => soundActions(s.draw)});
