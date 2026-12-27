// Avisos sonoros, los mismos tonos de RestoApp. El navegador exige un toque en la página antes de poder sonar.
const NOTES = {
  incoming: [[587.33, 0, .35, .25], [880, .12, .45, .28, 'triangle']],
  started: [[261.63, 0, .18, .3], [392, .12, .26, .32]],
  ready: [[1200, 0, 1.2, .4], [2410, 0, .8, .18]],
  cancelled: [[620, 0, .22, .34, 'triangle'], [440, .2, .22, .34, 'triangle'], [294, .4, .55, .38, 'triangle']],
  dispatched: [[523.25, 0, .35, .22], [659.25, .08, .38, .24, 'triangle'], [783.99, .16, .45, .26], [1046.5, .24, .7, .3, 'triangle']],
};
// Preferencias de este equipo: cada pantalla puede sonar distinto.
export const prefs = {on: true, volume: 80, incoming: true, started: true, ready: true, dispatched: true, cancelled: true, repeat: 0};
try { Object.assign(prefs, JSON.parse(localStorage.avisos || '{}')); } catch { /* preferencias dañadas: quedan las iniciales */ }
let ctx, out, awake = 0;
export const audio = {
  get on() { return prefs.on; }, get blocked() { return prefs.on && ctx?.state !== 'running'; },
  /** El mismo toque que desbloquea el audio no debe, además, silenciarlo. */
  get fresh() { return Date.now() - awake < 1200; }, change: () => {},
};
const level = () => { if (out) out.gain.value = prefs.volume / 100 * 2.5; };
export function setPrefs(d) { Object.assign(prefs, d); localStorage.avisos = JSON.stringify(prefs); level(); audio.change(); }
export async function unlock() {
  try {
    if (!ctx) {
      if (navigator.audioSession) navigator.audioSession.type = 'playback'; // iPhone: suena aunque esté en silencio
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      out = ctx.createGain(); level(); out.connect(ctx.createDynamicsCompressor()).connect(ctx.destination);
      ctx.onstatechange = () => { if (ctx.state === 'running') awake = Date.now(); audio.change(); };
    }
    if (ctx.state !== 'running') await Promise.race([ctx.resume(), new Promise(r => setTimeout(r, 500))]); // sin toque previo, resume() puede no responder nunca
  } catch { /* sin audio en este equipo */ }
}
export function play(name, test) {
  if (!test && (!prefs.on || !prefs[name])) return;
  if (ctx?.state !== 'running') return;
  for (const [freq, at, dur, gain, type = 'sine'] of NOTES[name]) {
    const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime + at;
    o.type = type; o.frequency.value = freq;
    g.gain.setValueAtTime(.0001, t); g.gain.linearRampToValueAtTime(gain, t + .02); g.gain.exponentialRampToValueAtTime(.0001, t + dur);
    o.connect(g).connect(out); o.start(t); o.stop(t + dur + .05);
  }
}
/** Repite un aviso mientras haya algo pendiente, si este equipo lo tiene configurado. */
export function nag(name, pending) {
  let at = Date.now();
  const t = setInterval(() => { if (!prefs.repeat || !pending()) at = Date.now(); else if (Date.now() - at >= prefs.repeat * 1000) { at = Date.now(); play(name); } }, 1000);
  return () => clearInterval(t);
}
// Cualquier toque reactiva el audio, también si el equipo se durmió o el navegador lo suspendió.
for (const e of ['pointerdown', 'pointerup', 'touchend', 'click', 'keydown']) addEventListener(e, () => { if (prefs.on && ctx?.state !== 'running') unlock(); }, {capture: true, passive: true});
document.addEventListener('visibilitychange', () => { if (!document.hidden && ctx && ctx.state !== 'running') unlock(); });
