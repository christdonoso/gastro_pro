// Lee reservas pegadas como texto (WhatsApp, Instagram). Tolera acentos, mayúsculas, negritas y formas distintas de escribir fecha y hora.
import {norm} from '../core.js';

export const FORMAT = 'Nombre: \nCantidad de personas: \nFecha: \nHora de llegada: \nFono contacto: ';
const LABELS = [
  ['name', /^(nombre|a nombre de|reserva a nombre de)/], ['party', /^(cantidad( de)?( personas| pax)?|n(ro|um|umero|°|º)?\.?\s*(de )?personas|personas|pax|comensales)/], ['date', /^(fecha|dia)/],
  ['hour', /^(hora|horario)( de)?( la)?( llegada| reserva)?/], ['phone', /^(fono|telefono|tel|celular|cel|contacto|numero|whatsapp)( de)?( contacto| telefono)?/], ['note', /^(nota|notas|observacion|observaciones|comentario|comentarios|motivo|ocasion)/],
];
const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'], DAYS = ['dom', 'lun', 'mar', 'mie', 'jue', 'vie', 'sab'];
const WORDS = {uno: 1, una: 1, dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6, siete: 7, ocho: 8, nueve: 9, diez: 10, once: 11, doce: 12, quince: 15, veinte: 20};
const make = (y, m, d) => { const x = new Date(y, m, d, 12); return x.getMonth() === m && x.getDate() === d ? x : null; };
const plus = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };

function readParty(text) {
  const t = norm(text), found = (t.match(/\d+/g) || []).map(Number);
  if (!found.length) return WORDS[t.match(/[a-z]+/g)?.find(w => WORDS[w])] || 0;
  return /adult/.test(t) && /nin/.test(t) ? found.reduce((a, b) => a + b, 0) : Math.max(...found);
}
/** Día de la reserva. Sin año se entiende el próximo que venga. */
export function readDate(text, now = new Date()) {
  const t = norm(text).trim(), today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12), coming = (m, d) => { const x = make(today.getFullYear(), m, d); return x && x < plus(today, -1) ? make(today.getFullYear() + 1, m, d) : x; };
  let r = t.match(/(\d{4})-(\d{1,2})-(\d{1,2})/); if (r) return make(+r[1], r[2] - 1, +r[3]);
  r = t.match(/(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(\d{2,4}))?/); if (r) return r[3] ? make(+r[3] + (r[3] < 100 ? 2000 : 0), r[2] - 1, +r[1]) : coming(r[2] - 1, +r[1]);
  r = t.match(new RegExp(`(\\d{1,2})\\s*(?:de\\s*)?(${MONTHS.join('|')}|set)[a-z]*(?:\\s*(?:de|del)?\\s*(\\d{4}))?`)); if (r) { const m = MONTHS.indexOf(r[2] === 'set' ? 'sep' : r[2]); return r[3] ? make(+r[3], m, +r[1]) : coming(m, +r[1]); }
  if (/pasado\s*manana/.test(t)) return plus(today, 2);
  if (/manana/.test(t)) return plus(today, 1);
  if (/hoy|esta noche/.test(t)) return today;
  r = t.match(/\d{1,2}/); if (r) { for (let n = 0; n < 62; n++) if (plus(today, n).getDate() === +r[0]) return plus(today, n); return null; }
  const w = DAYS.findIndex(d => new RegExp(`\\b${d}`).test(t)); return w < 0 ? null : plus(today, (w - today.getDay() + 7) % 7);
}
/** [hora, minuto, supuesta]: «9» o «8:30» se entienden de la noche o la tarde; el resultado se muestra antes de guardar. */
export function readHour(text) {
  const t = norm(text), r = t.match(/(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?/); if (!r) return null;
  let h = +r[1], guess = false; const m = r[2] ? +r[2] : /y media/.test(t) ? 30 : /y cuarto/.test(t) ? 15 : 0;
  if (h > 23 || m > 59) return null;
  if (/p\s*\.?\s*m|tarde|noche/.test(t)) h = h < 12 ? h + 12 : h; else if (/a\s*\.?\s*m\b|manana|madrugada/.test(t)) h = h === 12 ? 0 : h; else if (h > 0 && h < 12 && r[1][0] !== '0') { h += 12; guess = true; }
  return [h, m, guess];
}
const two = n => String(n).padStart(2, '0');

export function readBookings(text, now = new Date()) {
  const blocks = []; let field = null;
  for (const line of text.split(/\r?\n/)) {
    const clean = line.replace(/[*_~]/g, '').replace(/^[^\p{L}\d]+/u, ''), flat = norm(clean), hit = LABELS.map(([k, re]) => [k, flat.match(re)]).find(([, r]) => r);
    const cut = hit && clean.slice(hit[1][0].length), named = hit && (/^\s*[:=\-–]/.test(cut) || !cut.trim());
    if (named) { [field] = hit; if (field === 'name' || !blocks.length) blocks.push({}); blocks.at(-1)[field] = cut.replace(/^\s*[:=\-–]+/, '').trim(); }
    else if (clean.trim() && field && blocks.length) { const b = blocks.at(-1); if (!b[field]) b[field] = clean.trim(); } // el dato quedó en la línea siguiente
    else if (!clean.trim()) continue;
  }
  return blocks.filter(b => Object.values(b).some(Boolean)).map(b => {
    const missing = [], party = readParty(b.party || ''), date = readDate(b.date || '', now), hour = readHour(b.hour || ''), digits = (b.phone || '').replace(/\D/g, '');
    if (!b.name) missing.push('nombre'); if (!party) missing.push('cantidad de personas'); if (!date) missing.push('fecha'); if (!hour) missing.push('hora'); if (digits && (digits.length < 8 || digits.length > 15)) missing.push('un teléfono válido');
    let at = '', past = false;
    if (date && hour) { const d = hour[0] < 6 ? plus(date, 1) : date; at = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(hour[0])}:${two(hour[1])}`; past = new Date(at) < now - 36e5; } // «31 a las 00:30» es la noche del 31
    return {name: b.name || '', party, at, phone: digits, note: b.note || '', missing, guess: !!hour?.[2], past};
  });
}
