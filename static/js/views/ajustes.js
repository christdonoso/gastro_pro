import {day, formBody, formSheet, get, html, icon, post, readForm, seg, table, time, toast} from '../core.js';
import {can, config, drawShell} from '../app.js';
import {audio} from '../sound.js';
import {soundActions, soundPanel} from './_avisos.js';
import {cartaDesk} from './_carta_digital.js';
import {phoneAccess} from './_mesas.js';

const n = (name, label, suf, hint) => ({name, label, suf, hint, type: 'number', half: true, required: true});
const FEES = [['debit', 'Débito'], ['credit', 'Crédito'], ['transfer', 'Transferencia'], ['cash', 'Efectivo']];
/** Parámetros del local, por pestaña. Cada una guarda solo lo suyo. */
const PARAMS = {
  local: [
    {section: 'Datos del local', icon: 'home', hint: 'Aparecen en la carta, la precuenta y los comprobantes'}, {name: 'restaurant_name', label: 'Nombre', required: true, half: true, max: 80}, {name: 'legal_name', label: 'Razón social', half: true, max: 120}, {name: 'rut', label: 'RUT', half: true, max: 12}, {name: 'address', label: 'Dirección', half: true, max: 160},
    {section: 'Enlaces', icon: 'qr', hint: 'Para los códigos QR y las reseñas'}, {name: 'public_url', label: 'Dirección web pública', type: 'url', half: true, max: 200, place: 'https://', hint: 'Vacía usa la dirección con la que entras.'}, {name: 'review_url', label: 'Enlace para reseñas en Google', type: 'url', half: true, max: 200, place: 'https://', hint: 'En tu Perfil de Empresa de Google elige «Pedir reseñas» y copia el enlace. Vacío no muestra el botón.'}],
  servicio: [
    {section: 'Mesas y comandas', icon: 'table', hint: 'Cuándo una mesa pide atención en el plano y el comandero'}, n('no_order_alert', 'Mesa abierta sin pedir', 'min'), n('wait_alert', 'Espera máxima de un producto', 'min', 'O su tiempo de preparación, si es mayor.'), n('counter_alert', 'Venta de mostrador demorada', 'min'), n('booking_notice', 'Mostrar la reserva en la mesa', 'min antes'),
    {section: 'Monitor de cocina', icon: 'pot', hint: 'Minutos desde que llega la comanda'}, n('kitchen_mid', 'Amarillo: con retraso', 'min'), n('kitchen_late', 'Rojo: urgente', 'min'),
    {section: 'Monitor de barra', icon: 'cocktail', hint: 'Minutos desde que llega la comanda'}, n('bar_mid', 'Amarillo: con retraso', 'min'), n('bar_late', 'Rojo: urgente', 'min'),
    {section: 'Retiro y demanda', icon: 'bell'}, n('pickup_alert', 'Producto listo sin retirar', 'min', 'Se marca en rojo en el Monitor de salón y el comandero.'), n('rush_count', 'Aviso de alta demanda', 'en espera', 'Comandas sin empezar al mismo tiempo.'),
    {section: 'Insumos', icon: 'box'}, {name: 'consume_on', label: 'Descontar insumos de bodega', type: 'seg', options: [['ready', 'Al marcar listo'], ['paid', 'Al cobrar']]}],
  cobros: [
    {section: 'Propina', icon: 'heart'}, n('tip_rate', 'Propina sugerida', '%'), n('tip_floor_share', 'Parte para el salón', '%', 'El resto va a cocina y barra según sus turnos. El reparto debe acordarlo el equipo.'),
    {section: 'Clientes frecuentes', icon: 'star'}, {name: 'points_rate', label: 'Puntos por compra', type: 'decimal', suf: '%', half: true, required: true, hint: '1 punto equivale a $1 de descuento.'},
    {section: 'Comisiones por medio de pago', icon: 'card', hint: 'Valores de ejemplo: usa los de tu contrato para que la conciliación sea exacta'}, ...FEES.map(([k, label]) => ({name: 'fee_' + k, label, type: 'decimal', suf: '%', half: true, required: true})),
    {section: 'Turno de caja', icon: 'clock', hint: 'La caja nunca se cierra sola: el turno puede terminar después de medianoche'}, n('shift_hours', 'Recordar el cierre después de', 'horas', 'Solo muestra un aviso; se puede seguir atendiendo.'),
    {section: 'Equipo', icon: 'users'}, n('weekly_hours', 'Jornada semanal', 'horas')],
};
export default ({draw, reload, params}) => {
  const admin = can('admin'); let tab = !admin ? 'equipo' : ['cajas', 'carta'].includes(params[0]) ? params[0] : 'local', s = {};
  const flat = c => ({...c, ...Object.fromEntries(FEES.map(([k]) => ['fee_' + k, c.fees[k]]))});
  const register = r => formSheet({title: r ? r.name : 'Nueva caja', ic: 'cash', sub: r?.main ? 'Es la caja principal: atiende todos los salones que no estén en otra.' : 'Se abre, cobra y se cierra por separado, con su propio arqueo.', values: r || {rooms: []}, label: r ? 'Guardar' : 'Crear caja',
    fields: [{name: 'name', label: 'Nombre', required: true, max: 60, place: 'Ej. Heladería, Terraza, Tienda 2'}, ...(r?.main ? [] : [{name: 'rooms', label: 'Salones que atiende', type: 'multi', options: s.reg.rooms, hint: 'Sin salones, sirve solo para ventas de mostrador.'}])],
    save: async d => { s.reg = await post('registers', {...d, id: r?.id, active: true}); draw(); toast(r ? 'Caja guardada' : 'Caja creada'); }});
  const desk = cartaDesk({draw});
  const views = {
    carta: () => desk.render(),
    equipo: () => html`<div class="form"><fieldset class="fs"><legend><i>${icon('volume')}</i><span class="grow">Sonido de los avisos<small>Se guarda solo en este equipo o teléfono</small></span></legend>${soundPanel()}</fieldset>
      ${can('floor', 'charge', 'cash') ? html`<fieldset class="fs"><legend><i>${icon('phone')}</i><span class="grow">Comandero en el teléfono<small>Ábrelo escaneando un código</small></span></legend><button class="btn full" data-do="phone">${icon('qr')}Mostrar código QR</button></fieldset>` : ''}
      <fieldset class="fs"><legend><i>${icon('id')}</i><span class="grow">Mi perfil<small>Tus datos, contraseña y PIN</small></span></legend><button class="btn full" data-do="profile">${icon('user')}Abrir mi perfil</button></fieldset></div>`,
    ...Object.fromEntries(Object.entries(PARAMS).map(([k, fields]) => [k, () => html`<form class="form" data-submit="save" data-key="p${k}">${formBody(fields, s.values)}<div class="savebar"><button class="btn pri lg full">${icon('check')}Guardar cambios</button></div></form>`])),
    cajas: () => html`<section class="card"><header><div><h2>Cajas del local</h2><span class="small mute">Con varias tiendas, cada caja se abre y cierra sola. Un salón cerrado no detiene a los demás.</span></div><button class="btn pri" data-do="register">${icon('plus')}Caja</button></header><div class="list">${s.reg.rows.map(r => html`<div style="flex-wrap:wrap" data-key="c${r.id}"><span class="grow" style="min-width:180px"><strong class="strong">${r.name}</strong>${r.main ? html` <span class="pill blue">Principal</span>` : ''}${r.open ? html` <span class="pill green">Abierta</span>` : ''}<br><span class="small mute">${!r.active ? 'Inactiva' : r.rooms.length ? `Atiende ${s.reg.rooms.filter(x => r.rooms.includes(x.id)).map(x => x.name).join(', ')}` : 'Solo ventas de mostrador'}</span></span>${r.active ? html`<button class="btn sm" data-do="register" data-id="${r.id}">${icon('edit')}Editar</button>` : ''}${r.main ? '' : html`<button class="btn sm" data-do="regToggle" data-id="${r.id}">${r.active ? 'Desactivar' : 'Activar'}</button>`}</div>`)}</div></section>`,
    qr: () => html`<section class="card"><header><div><h2>Códigos QR de las mesas</h2><span class="small mute">Imprímelos una vez. Abren la carta y permiten pedir y llamar al garzón.</span></div><button class="btn pri" data-do="print">${icon('print')}Imprimir</button></header><div id="qrs" class="print grid" style="--min:170px">${s.qr.map(t => html`<div class="card" style="text-align:center;break-inside:avoid"><div class="qr" data-svg="${t.number}"></div><h2>Mesa ${t.number}</h2><span class="small mute">Escanea para ver la carta</span></div>`)}</div></section>`,
    registro: () => html`<section class="card"><header><h2>Registro de acciones sensibles</h2></header>${s.audit.length ? table(['Fecha', 'Persona', 'Acción', 'Detalle'], s.audit.map(a => html`<tr><td>${day(a.at)} ${time(a.at)}</td><td>${a.user}</td><td class="strong">${a.action}</td><td>${a.detail}</td></tr>`)) : html`<p class="mute">Sin registros.</p>`}</section>`,
  };
  const paint = () => { if (tab === 'qr') document.querySelectorAll('#qrs .qr').forEach((el, i) => { el.innerHTML = s.qr[i].svg; }); };
  return {
    topics: [], mounted() { audio.change = () => { if (tab === 'equipo') draw(); }; }, stop() { audio.change = () => {}; },
    async load() { if (!admin) return; const [c, r, a, q] = await Promise.all([get('config'), get('registers'), tab === 'registro' ? get('audit') : {rows: []}, tab === 'qr' ? get('tables/qr') : {rows: []}, tab === 'carta' && desk.load()]); s = {values: flat(c), reg: r, audit: a.rows, qr: q.rows}; },
    render: () => html`<div class="page">${admin ? seg([['local', 'Local'], ['carta', 'Carta digital'], ['servicio', 'Servicio y monitores'], ['cobros', 'Cobros y propinas'], ['cajas', 'Cajas'], ['qr', 'QR de mesas'], ['equipo', 'Este equipo'], ['registro', 'Registro']], tab, 'tab') : ''}${views[tab]()}</div>`,
    actions: {
      tab: async el => { tab = el.dataset.v; await reload(); paint(); }, register: el => register(s.reg.rows.find(r => r.id === +el.dataset.id)), regToggle: async el => { const r = s.reg.rows.find(x => x.id === +el.dataset.id); s.reg = await post('registers', {id: r.id, name: r.name, active: !r.active}); draw(); toast(r.active ? 'Caja desactivada' : 'Caja activada'); }, print: () => print(),
      ...desk.actions, ...soundActions(draw), phone: phoneAccess, profile: () => { location.hash = '#/perfil'; },
      save: async form => {
        const d = readForm(form, PARAMS[tab]);
        if (tab === 'cobros') { d.fees = {}; for (const [k] of FEES) { d.fees[k] = d['fee_' + k]; delete d['fee_' + k]; } }
        const c = await post('config', d); s.values = flat(c); Object.assign(config, c); drawShell(); toast('Configuración guardada');
      },
    },
  };
};
