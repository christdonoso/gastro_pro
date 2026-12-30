// Textos fijos de la carta digital en cada idioma. Los nombres de los productos se traducen en su ficha.
export const LANGS = {es: 'Español', en: 'English'};
export const TAGS = {
  sin_gluten: ['M12 21V9M12 9c-3 0-4-2-4-4 3 0 4 2 4 4zM12 9c3 0 4-2 4-4-3 0-4 2-4 4zM12 14c-3 0-4-2-4-4 3 0 4 2 4 4zM12 14c3 0 4-2 4-4-3 0-4 2-4 4zM4 20L20 4', 'Sin gluten', 'Gluten free'],
  sin_lactosa: ['M9 3h6v4l2 3v11H7V10l2-3zM9 7h6M4 20L20 4', 'Sin lactosa', 'Lactose free'],
  vegetariano: ['M12 21c0-7 2-11 8-13-1 7-4 10-8 10M12 21C12 14 9 9 4 7c0 6 3 9 8 10', 'Vegetariano', 'Vegetarian'],
  vegano: ['M5 20c0-9 5-14 15-15 0 10-5 15-13 13M5 20c2-5 5-8 9-10', 'Vegano', 'Vegan'],
  picante: ['M17 6c2 7-4 14-13 14 6-3 7-7 8-12M17 6c-2-1-4 0-5 2M17 6c0-2 1-3 3-3', 'Picante', 'Spicy'],
};
const T = {
  search: ['Buscar productos…', 'Search the menu…'], filters: ['Filtros', 'Filters'], clear: ['Quitar filtros', 'Clear filters'], results: ['Resultados', 'Results'],
  none: ['Nada por aquí', 'Nothing here'], none2: ['Prueba con otra búsqueda o quita los filtros.', 'Try another search or clear the filters.'],
  table: ['Mesa', 'Table'], language: ['Idioma', 'Language'], recommended: ['Recomendados', 'Recommended'], out: ['Agotado', 'Sold out'], contains: ['Contiene', 'Contains'],
  choose: ['Elige', 'Choose'], note: ['¿Algo que debamos saber?', 'Anything we should know?'], notePh: ['Alergias, sin sal…', 'Allergies, no salt…'],
  add: ['Agregar', 'Add'], added: ['Agregado a tu pedido', 'Added to your order'], myOrder: ['Ver mi pedido', 'View my order'], order: ['Tu pedido', 'Your order'],
  orderSub: ['Tu garzón lo confirma y pasa a cocina.', 'Your waiter confirms it before it goes to the kitchen.'], send: ['Pedir', 'Order'], sent: ['Pedido enviado. Tu garzón lo confirmará', 'Order sent. Your waiter will confirm it'],
  call: ['Llamar al garzón', 'Call the waiter'], called: ['Tu garzón ya fue avisado', 'Your waiter is on the way'], arrive: ['Para pedir desde aquí, avísale a tu garzón que llegaste.', 'To order from here, let your waiter know you have arrived.'],
  bill: ['Mi cuenta', 'My bill'], gone: ['Un producto de tu pedido se agotó', 'An item in your order sold out'], see: ['Ver producto', 'See item'], close: ['Cerrar', 'Close'], remove: ['Quitar', 'Remove'], other: ['Otros', 'Other'],
  less: ['Menos', 'Less'], more: ['Más', 'More'], map: ['Cómo llegar', 'Directions'], photo: ['Foto', 'Photo'],
};
const at = {es: 0, en: 1};
export let lang = 'es';
export const setLang = (value, allowed) => { lang = value === 'es' || allowed.includes(value) ? value : 'es'; document.documentElement.lang = lang; };
export const t = key => T[key][at[lang]];
export const tagName = key => TAGS[key][1 + at[lang]];
/** Nombre o descripción en el idioma elegido; si falta la traducción, en español. */
export const tr = (row, field = 'name') => row.i18n?.[lang]?.[field] || row[field] || '';
