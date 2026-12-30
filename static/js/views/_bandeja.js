/** Un solo lugar para las tarjetas flotantes: cada módulo dibuja las suyas y se apilan sin taparse. */
export function tray(name) {
  let box = document.getElementById('avisos');
  if (!box) { box = document.createElement('div'); box.id = 'avisos'; box.setAttribute('role', 'status'); document.body.append(box); }
  const own = document.createElement('div'); own.dataset.de = name; box.append(own);
  return own;
}
