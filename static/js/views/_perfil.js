import {formSheet, get, post, sheet, html, icon, toast} from '../core.js';

/** Datos propios y cambio de contraseña, sin depender de un administrador. */
export default async function profile() {
  const p = await get('profile');
  formSheet({title: 'Mi perfil', sub: `${p.username} · ${p.role_name}`, ic: 'id', wide: true, values: p, fields: [
    {section: 'Datos personales', icon: 'user'}, {name: 'first_name', label: 'Nombre', required: true, half: true}, {name: 'last_name', label: 'Apellido', half: true}, {name: 'email', label: 'Correo', type: 'email', half: true}, {name: 'phone', label: 'Teléfono', type: 'tel', half: true, place: '9 1234 5678'}, {name: 'birth_date', label: 'Fecha de nacimiento', type: 'date', half: true}, {name: 'address', label: 'Dirección', half: true},
    {section: 'En caso de emergencia', icon: 'heart'}, {name: 'emergency_name', label: 'Contacto', half: true}, {name: 'emergency_phone', label: 'Teléfono', type: 'tel', half: true},
    {section: 'PIN', icon: 'lock', hint: 'Para cambiar rápido de usuario en un equipo compartido.'}, {name: 'pin', label: 'Nuevo PIN', type: 'password', half: true, auto: 'new-password', hint: 'Vacío mantiene el actual.'}],
    extra: html`<button class="btn" data-do="pass">${icon('lock')}Cambiar contraseña</button>`,
    actions: s => ({pass: () => { s.close(); formSheet({title: 'Cambiar contraseña', ic: 'lock', fields: [{name: 'current', label: 'Contraseña actual', type: 'password', required: true, auto: 'current-password'}, {name: 'password', label: 'Contraseña nueva', type: 'password', required: true, auto: 'new-password', hint: 'Mínimo 8 caracteres.'}, {name: 'again', label: 'Repite la nueva', type: 'password', required: true, auto: 'new-password'}],
      save: async d => { if (d.password !== d.again) throw new Error('Las contraseñas nuevas no coinciden.'); await post('profile', d); toast('Contraseña cambiada'); }}); }}),
    save: async d => { await post('profile', d); toast('Perfil actualizado'); }});
}
