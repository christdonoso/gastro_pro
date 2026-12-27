// Textos fijos de la carta digital en cada idioma. Los nombres de los productos se traducen en su ficha.
export const LANGS = {es: 'Español', en: 'English', fr: 'Français'};
export const TAGS = {
  sin_gluten: ['M12 21V9M12 9c-3 0-4-2-4-4 3 0 4 2 4 4zM12 9c3 0 4-2 4-4-3 0-4 2-4 4zM12 14c-3 0-4-2-4-4 3 0 4 2 4 4zM12 14c3 0 4-2 4-4-3 0-4 2-4 4zM4 20L20 4', 'Sin gluten', 'Gluten free', 'Sans gluten'],
  sin_lactosa: ['M9 3h6v4l2 3v11H7V10l2-3zM9 7h6M4 20L20 4', 'Sin lactosa', 'Lactose free', 'Sans lactose'],
  vegetariano: ['M12 21c0-7 2-11 8-13-1 7-4 10-8 10M12 21C12 14 9 9 4 7c0 6 3 9 8 10', 'Vegetariano', 'Vegetarian', 'Végétarien'],
  vegano: ['M5 20c0-9 5-14 15-15 0 10-5 15-13 13M5 20c2-5 5-8 9-10', 'Vegano', 'Vegan', 'Végan'],
  picante: ['M17 6c2 7-4 14-13 14 6-3 7-7 8-12M17 6c-2-1-4 0-5 2M17 6c0-2 1-3 3-3', 'Picante', 'Spicy', 'Épicé'],
};
const T = {
  search: ['Buscar productos…', 'Search the menu…', 'Rechercher…'], filters: ['Filtros', 'Filters', 'Filtres'], clear: ['Quitar filtros', 'Clear filters', 'Effacer les filtres'], results: ['Resultados', 'Results', 'Résultats'],
  none: ['Nada por aquí', 'Nothing here', 'Rien ici'], none2: ['Prueba con otra búsqueda o quita los filtros.', 'Try another search or clear the filters.', 'Essayez une autre recherche ou effacez les filtres.'],
  table: ['Mesa', 'Table', 'Table'], language: ['Idioma', 'Language', 'Langue'], recommended: ['Recomendados', 'Recommended', 'Recommandés'], out: ['Agotado', 'Sold out', 'Épuisé'], contains: ['Contiene', 'Contains', 'Contient'],
  choose: ['Elige', 'Choose', 'Choisissez'], note: ['¿Algo que debamos saber?', 'Anything we should know?', 'Une remarque ?'], notePh: ['Alergias, sin sal…', 'Allergies, no salt…', 'Allergies, sans sel…'],
  add: ['Agregar', 'Add', 'Ajouter'], added: ['Agregado a tu pedido', 'Added to your order', 'Ajouté à votre commande'], myOrder: ['Ver mi pedido', 'View my order', 'Voir ma commande'], order: ['Tu pedido', 'Your order', 'Votre commande'],
  orderSub: ['Tu garzón lo confirma y pasa a cocina.', 'Your waiter confirms it before it goes to the kitchen.', 'Votre serveur la confirme avant la cuisine.'], send: ['Pedir', 'Order', 'Commander'], sent: ['Pedido enviado. Tu garzón lo confirmará', 'Order sent. Your waiter will confirm it', 'Commande envoyée. Votre serveur la confirmera'],
  call: ['Llamar al garzón', 'Call the waiter', 'Appeler le serveur'], called: ['Tu garzón ya fue avisado', 'Your waiter is on the way', 'Votre serveur a été prévenu'], arrive: ['Para pedir desde aquí, avísale a tu garzón que llegaste.', 'To order from here, let your waiter know you have arrived.', 'Pour commander ici, prévenez votre serveur de votre arrivée.'],
  bill: ['Mi cuenta', 'My bill', 'Mon addition'], gone: ['Un producto de tu pedido se agotó', 'An item in your order sold out', 'Un article de votre commande est épuisé'], see: ['Ver producto', 'See item', 'Voir le plat'], close: ['Cerrar', 'Close', 'Fermer'], remove: ['Quitar', 'Remove', 'Retirer'], other: ['Otros', 'Other', 'Autres'],
  less: ['Menos', 'Less', 'Moins'], more: ['Más', 'More', 'Plus'], map: ['Cómo llegar', 'Directions', 'Itinéraire'], photo: ['Foto', 'Photo', 'Photo'],
};
const at = {es: 0, en: 1, fr: 2};
export let lang = 'es';
export const setLang = (value, allowed) => { lang = value === 'es' || allowed.includes(value) ? value : 'es'; document.documentElement.lang = lang; };
export const t = key => T[key][at[lang]];
export const tagName = key => TAGS[key][1 + at[lang]];
/** Nombre o descripción en el idioma elegido; si falta la traducción, en español. */
export const tr = (row, field = 'name') => row.i18n?.[lang]?.[field] || row[field] || '';
