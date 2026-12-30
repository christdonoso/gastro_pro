# Gastro Pro

Gestión de restaurante hecha con Django: salón, cocina, bodega, equipo, finanzas y clientes en una sola aplicación.
Toma la estética de `gastro_app`, que no se modificó.

## Usarla

```bash
env/bin/python manage.py runserver
```

Abre <http://127.0.0.1:8000>. La base `db.sqlite3` ya trae tus usuarios (con sus mismas contraseñas), mesas, carta, recetas e insumos.

### Probarla con datos ficticios

Crea un restaurante con 28 días de historia, sin tocar tu base. Elige tú la clave:

```bash
DB_FILE=demo.sqlite3 env/bin/python manage.py demo --clave ELIGE-UNA-CLAVE
```

```bash
DB_FILE=demo.sqlite3 env/bin/python manage.py runserver
```

Usuarios: `admin`, `sofia` (supervisión), `diego` y `camila` (garzones), `tomas` e `ines` (cocina), `bruno` (barra), `clara` (caja) y `raul` (bodega). PIN de todos: 1234.

### Celulares y tablets en la misma red wifi

```bash
env/bin/python manage.py runserver 0.0.0.0:8000
```

En **Salón**, el botón del teléfono muestra un QR que abre el comandero (`http://IP-DE-ESTE-EQUIPO:8000/comandero/`). Se puede agregar a la pantalla de inicio. Para que los QR funcionen, entra también con esa IP en el computador o escríbela en **Configuración → Local → Dirección web pública**.

## Antes del primer servicio

1. **Usuarios y roles**: crea a cada trabajador, revisa roles, define PIN y costo por hora (sin él, el costo laboral queda en cero).
2. **Configuración → Cobros y propinas**: comisiones reales de tu contrato, propina y reparto.
3. **Bodega**: costo, mínimo y proveedor de cada insumo.
4. **Carta**: estación, minutos de preparación y receta de cada plato.
5. **Configuración → QR de mesas**: imprime los códigos.

## Un servicio

| Momento | Quién | Dónde |
|---|---|---|
| Lista de apertura y fondo inicial | Caja | Equipo, Caja |
| Tocar mesa → escribir el producto → Enviar | Garzón | Comandero (teléfono) o Salón |
| Empezar → Marcar lista, en orden de llegada | Cocina | Monitor de cocina |
| Lo mismo, solo con bebidas y cócteles | Barra | Monitor de barra |
| Retirar y **marcar entregado** (cocina y barra no pueden) | Garzones | Comandero o Monitor de salón |
| El cliente devuelve algo: tocar **Devolver**, elegir el motivo y si se **arregla** (el mismo producto vuelve, sin merma), se repone o no se cobra | Garzón (no cobrarlo: quien puede anular) | Comandero o Salón |
| Devolver algo **ya pagado** (reponerlo o devolver el dinero) antes de cerrar la caja | Caja; el dinero, con permiso de anular | Ventas → abrir la mesa → **Devolver** |
| Mostrar **Cuenta QR** mientras llega la máquina | Garzón | Salón |
| Cobrar: una tarjeta muestra total, propina, vuelto y la opinión del cliente | Garzón, caja | Salón |
| Lista de cierre, arqueo ciego y reparto de propinas | Caja | Equipo, Caja |

**Sin caja abierta el salón está cerrado**: no se pueden abrir mesas, comandar, sentar reservas ni recibir pedidos por QR. La caja no se cierra mientras queden cuentas abiertas o pedidos pagados sin entregar: si el salón olvidó marcarlos, se confirman uno a uno en **Caja → Para cerrar la caja**.

**Listas diarias**: para abrir la caja y comandar deben estar firmadas las listas de apertura, y para cerrar la última caja, las de cierre. Valen por turno: al volver a abrir se firman de nuevo. Se editan en **Equipo → Listas diarias**.

**El turno puede cruzar la medianoche**: la caja nunca se cierra sola. Todo lo vendido hasta el cierre cuenta en el día en que se abrió, y si se reabre antes de las 6:00 sigue siendo el día anterior. Si pasa mucho tiempo abierta solo aparece un recordatorio, cuyo plazo se cambia en **Configuración → Cobros y propinas**.

**Varias cajas o tiendas**: se crean en **Configuración → Cajas**, indicando qué salones atiende cada una. Cada caja abre, cobra y cierra por separado. En **Caja** queda el historial por fecha con el desglose de cada turno, y en **Equipo → Historial**, lo que se marcó en cada lista de apertura y cierre.

Cada pantalla suena al llegar, empezar, quedar lista, entregarse o anularse una comanda. Lo anulado queda tachado en cocina o barra con un aviso rojo hasta que alguien toca **Entendido**. El navegador exige **un toque en la pantalla** para permitir el audio: usa la franja *Toca aquí para activar el sonido* al encender el monitor. El volumen, qué avisos suenan y si se repiten se eligen por equipo en **Configuración → Este equipo**, o con el engranaje del monitor.

**Pantalla completa** deja solo el monitor (cocina, barra, salón y plano); **Volver** o Esc devuelven el menú. El menú lateral agrupa las secciones: cada grupo se pliega y **Contraer menú** lo deja solo con iconos. Cada persona conserva su elección en ese equipo.

Qué llega a cada monitor se define en **Carta → Categorías y estaciones**.

El stock se descuenta cuando cocina marca **Listo**. Se puede cambiar a «al cobrar» en Configuración.

**Reservas**: *Reserva rápida* lee el mensaje pegado del cliente (nombre, personas, fecha, hora y fono) y admite varias seguidas; *Formulario* permite anotarlas a mano. Cada una guarda su canal (WhatsApp, Instagram…). En la vista del día, el anfitrión suma a las personas a medida que llegan, ve la mesa asignada y la abre.

**Cortesías y descuentos**: el garzón los pide desde la cuenta con un motivo. Quien tiene el permiso *Aprobar descuentos y cortesías* recibe el aviso y puede aprobar, modificar, rechazar o dar permiso al garzón para hacer ese cambio una vez, durante 15 minutos. El historial está en **Ventas → Cortesías y descuentos**.

**Mi perfil**: cada persona mantiene sus datos, su contacto de emergencia, su contraseña y su PIN.

## Ingresar compras, productos y stock

- **Compras → Registrar factura**: un solo formulario ingresa el stock, actualiza el costo y deja la cuenta por pagar. Admite varios impuestos por línea, gastos como flete, archivo adjunto y vincular una orden. Si el insumo o el proveedor no existe, se crea ahí mismo.
- **Configuración → Carta digital** (también en **Carta → Carta digital**): plantilla, colores, fondos, letra, logo, portada, recomendados, aviso emergente, buscador, filtros, idiomas, pedidos desde la mesa y redes, con vista previa en vivo. La foto, la pestaña y el horario de cada categoría están en **Carta → Categorías**; las etiquetas y traducciones, en cada producto.
- **Ventas**: una fila por mesa con Venta, Propina y Total; al abrirla se ven sus cobros, cada cliente y los productos. «Por cobro» muestra un pago por fila para cuadrar comprobantes.
- **Carta → Producto**: precio, receta, costo en vivo, foto y preguntas al pedir en la misma ficha. En **Lista**, el interruptor deja cada producto disponible o no en la carta y el comandero.
- **Carta → Variedades**: insumos que se eligen al pedir, como los sabores de una lata de 220 cc. Se venden solos o se agregan a una receta (la piscola lleva 1 lata, Coca-Cola o Sprite), y bodega descuenta solo lo elegido. Un sabor sin stock aparece agotado sin retirar el producto.
- **Carta → Combos**: varios productos por un precio, como 2 mojitos por $9.990. Cada unidad se comanda por separado, ahora o después, y descuenta su propia receta.
- **Bodega**: conteos, mermas, movimientos con exportación y auditoría (lo esperado por receta contra lo registrado).

## Qué no hace por sí sola

- **Boletas de venta**: no se emiten ni se registran; no hay integración con el SII.
- **Pagos con tarjeta**: registra el medio de pago. No se comunica con la máquina ni cobra en línea.
- **WhatsApp**: abre el chat con el mensaje escrito; lo envía una persona.
- **Bancos**: la cartola se pega a mano.
- **Asistencia**: no se registra. El costo laboral y el reparto de propinas de cocina y barra usan los turnos planificados en **Equipo → Turnos**.
- **Comisiones** iniciales: son valores de ejemplo.
- **Reparto de propinas**: 70/30 es un punto de partida; el reparto debe acordarlo el equipo.

## Producción

`runserver` sirve para probar, no para operar abierto a internet. Para publicarla:

1. En `.env`: `DEBUG=0`, `ALLOWED_HOSTS=tu-dominio.cl` y `CSRF_TRUSTED_ORIGINS=https://tu-dominio.cl`.
2. `env/bin/python manage.py collectstatic` en cada actualización, y luego reinicia el servidor. Cada versión queda en su propia carpeta dentro de `staticfiles/`.
3. Un servidor WSGI (`config.wsgi`) detrás de un proxy con HTTPS que entregue `/static/` y `/media/`.
4. Respaldo diario:

```bash
sqlite3 db.sqlite3 ".backup respaldo.sqlite3"
```

## Desarrollo

- `apps/`: un módulo por área. Reglas de negocio en `services.py`, rutas en `config/urls.py`.
- `static/js/views/`: una pantalla por archivo, cargada solo al abrirla. Sin compilación.
- Pruebas: `env/bin/python manage.py test --parallel 4`.
- Rellenar solo los datos vacíos desde la app anterior: `manage.py importar --completar ../gastro_app/db.sqlite3`.
- Los adjuntos de facturas quedan en `privado/`, fuera de `/media/`. Inclúyela en los respaldos.
- Importar otra vez, sobre una base nueva: `manage.py migrate` y luego `manage.py importar ../gastro_app/db.sqlite3`.

## Puntos y evaluación en la precuenta

Cada precuenta, de la mesa o de una cuenta separada, permite consultar puntos con el celular, usarlos o seguir acumulando, registrarse si el número es nuevo y evaluar la visita. La evaluación es interna y se lee en **Clientes → Encuestas**; la atención se califica aparte. El garzón ve las opiniones de sus mesas en **Mi turno**, solo cuando ya pagaron, y quien administra clientes recibe un aviso inmediato de las notas de 3 o menos. El botón para reseñar en Google aparece al completar **Configuración → Local → Enlace para reseñas en Google**.
