// Mi perfil: cada persona mantiene sus datos, su contraseña y su PIN.
import {$, block, day, formBody, formSheet, get, html, icon, money, post, readForm, toast} from '../core.js';
import {can, me} from '../app.js';

const F = {
  me: [{name: 'first_name', label: 'Nombre', required: true, half: true}, {name: 'last_name', label: 'Apellido', half: true}, {name: 'birth_date', label: 'Fecha de nacimiento', type: 'date', half: true}, {name: 'rut', label: 'RUT', half: true, place: '12.345.678-5', max: 12}],
  contact: [{name: 'phone', label: 'Celular', type: 'tel', half: true, place: '9 1234 5678'}, {name: 'email', label: 'Correo', type: 'email', half: true}, {name: 'address', label: 'Dirección', max: 160}],
  sos: [{name: 'emergency_name', label: 'A quién llamar', half: true, max: 100, place: 'Ej. Rosa, mamá'}, {name: 'emergency_phone', label: 'Su teléfono', type: 'tel', half: true}],
};
const JOB = {full: 'Jornada completa', part: 'Jornada parcial', temp: 'Temporal'};
const NEEDED = ['last_name', 'birth_date', 'rut', 'phone', 'address', 'emergency_name', 'emergency_phone'];

export default ({draw, root}) => {
  let p, shift = null;
  const fields = () => [...F.me.filter(f => f.name !== 'rut' || !p.fixed), ...F.contact, ...F.sos];
  const pass = () => formSheet({title: 'Cambiar contraseña', ic: 'lock', fields: [{name: 'current', label: 'Contraseña actual', type: 'password', required: true, auto: 'current-password'}, {name: 'password', label: 'Contraseña nueva', type: 'password', required: true, auto: 'new-password', hint: 'Mínimo 8 caracteres.'}, {name: 'again', label: 'Repite la nueva', type: 'password', required: true, auto: 'new-password'}],
    save: async d => { if (d.password !== d.again) throw new Error('Las contraseñas nuevas no coinciden.'); await post('profile', d); toast('Contraseña cambiada'); }});
  const pin = () => formSheet({title: p.has_pin ? 'Cambiar PIN' : 'Crear PIN', ic: 'lock', sub: 'Sirve para cambiar rápido de usuario en un equipo compartido.', fields: [{name: 'pin', label: 'PIN nuevo, de 4 a 6 números', type: 'password', required: true, max: 6, auto: 'new-password'}],
    save: async d => { await post('profile', {...p, pin: d.pin}); p.has_pin = true; toast('PIN guardado'); draw(); }});
  return {
    topics: [],
    async load() { [p, shift] = await Promise.all([get('profile'), can('floor') ? get('shift/mine') : null]); p.fixed = !!p.rut; },
    render() {
      const name = `${p.first_name} ${p.last_name}`.trim() || p.username, left = NEEDED.filter(k => !p[k]).length;
      return html`<div class="page"><section class="card who"><span class="face">${name.split(' ').map(w => w[0]).slice(0, 2).join('').toUpperCase()}</span><div class="grow"><h2>${name}</h2><span class="mute">${[p.position || p.role_name, JOB[p.employment], p.hired && `desde el ${day(p.hired)}`].filter(Boolean).join(' · ')}</span><br><span class="small mute">Usuario: ${p.username}</span></div>${left ? html`<span class="pill amber">${left === 1 ? 'Falta 1 dato' : `Faltan ${left} datos`}</span>` : html`<span class="pill green">${icon('check')}Datos completos</span>`}</section>
        <div class="cols perfil"><form class="stack" style="gap:14px;min-width:0" data-submit="save">${block('user', 'Datos personales', '', html`${formBody(fields().slice(0, p.fixed ? 3 : 4), p)}${p.fixed ? html`<p class="small mute">RUT ${p.rut}. Si está mal, pídele a administración que lo corrija.</p>` : ''}`)}${block('phone', 'Contacto', 'Solo lo ve administración', formBody(F.contact, p))}${block('heart', 'En caso de emergencia', '', formBody(F.sos, p))}<button class="btn pri lg">${icon('check')}Guardar mis datos</button></form>
          <aside>${shift ? html`<div class="sum"><h3>Mi turno</h3><div><span>Mesas pagadas</span><b class="num strong">${shift.visits}</b></div><div><span>Venta</span><b class="num strong">${money(shift.net)}</b></div><div><span>Propina</span><b class="num strong">${money(shift.tip)}</b></div><button class="btn sm" data-do="shift">${icon('star')}Ver mis opiniones</button></div>` : ''}
            <div class="sum"><h3>Acceso</h3><button class="btn" data-do="pass">${icon('lock')}Cambiar contraseña</button><button class="btn" data-do="pin">${icon('grid')}${p.has_pin ? 'Cambiar PIN' : 'Crear PIN'}</button></div></aside></div></div>`;
    },
    actions: {
      pass, pin, shift: async () => (await import('./_cierre.js')).myShift(),
      save: async form => {
        p = {...p, ...await post('profile', readForm(form, fields()))}; p.fixed = !!p.rut;
        me.name = `${p.first_name} ${p.last_name}`.trim(); $('#who').textContent = me.name; toast('Datos guardados'); draw(); root.scrollTop = 0;
      },
    },
  };
};
