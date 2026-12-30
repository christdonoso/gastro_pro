from collections import defaultdict
from uuid import uuid4

from django.db.models import Prefetch
from django.utils import timezone

from apps.core.http import to_int, to_text
from apps.core.models import Config, Pulse, audit
from apps.menu.models import Combo, Modifier, Product, Promotion
from apps.stock.models import Movement
from apps.stock.services import MILLI, consume, ensure_available, move, refresh_availability

from .models import Booking, Line, Order, Register, Table, Ticket


# --- Precios ----------------------------------------------------------------

def round_div(a, b):
    return (2 * a + b) // (2 * b)


def live_promotions(channel, now=None):
    now = timezone.localtime(now)
    promos = Promotion.objects.filter(active=True).prefetch_related('categories', 'products')
    return [
        (p, {c.pk for c in p.categories.all()}, {x.pk for x in p.products.all()})
        for p in promos if p.live(now, channel)
    ]


def best_promo(product, promos):
    """Primero el descuento directo más alto; si no hay, 2x1 y luego combo."""
    fits = [p for p, cats, prods in promos
            if product.pk in prods or (p.kind != Promotion.COMBO and (product.category_id in cats or not (cats or prods)))]
    rank = {Promotion.PERCENT: 2, Promotion.TWO: 1, Promotion.COMBO: 0}
    return max(fits, key=lambda p: (rank[p.kind], p.value), default=None)


def promo_price(price, promo):
    return round_div(price * (100 - min(promo.value, 100)), 100) if promo and promo.kind == Promotion.PERCENT else price


def price_order(order, lines=None):
    """Desglose por línea: bruto, descuento, neto y saldo por pagar."""
    lines = [l for l in (order.lines.all() if lines is None else lines) if l.status not in (Line.VOID, Line.REQUESTED)]
    off = defaultdict(int)
    groups = defaultdict(list)
    for line in lines:
        if line.promo_id and line.promo.kind != Promotion.PERCENT:
            groups[line.promo].append(line)
    for promo, members in groups.items():
        units = sorted((l.price, l.pk) for l in members for _ in range(l.qty))[::-1]
        if promo.kind == Promotion.TWO:
            for price, pk in units[1::2]:
                off[pk] += price
        else:
            needed = [p.pk for p in promo.products.all()]
            pools = {pk: [(l.price, l.pk) for l in members if l.product_id == pk for _ in range(l.qty)] for pk in needed}
            for index in range(min((len(pool) for pool in pools.values()), default=0)):
                combo = [pools[pk][index] for pk in needed]
                full = sum(price for price, _ in combo)
                saving = left = max(0, full - promo.value)
                for price, pk in combo[:-1]:
                    part = saving * price // full if full else 0
                    off[pk] += part
                    left -= part
                off[combo[-1][1]] += min(left, combo[-1][0])
    rows = []
    for line in lines:
        gross = (line.price if line.base_price is None else line.base_price) * line.qty  # lo rebajado se muestra como descuento
        net = line.price * line.qty - off[line.pk]
        net -= round_div(net * order.discount_pct, 100)
        rows.append({'line': line, 'gross': gross, 'net': net, 'due': max(0, net - line.paid)})
    return rows


def totals(order, lines=None):
    rows = price_order(order, lines)
    gross, net = sum(r['gross'] for r in rows), sum(r['net'] for r in rows)
    return {'gross': gross, 'discount': gross - net, 'net': net, 'due': sum(r['due'] for r in rows)}


def open_sales():
    """Mesas y pedidos abiertos, con lo comandado que aún no se cobra. Aparecen desde que se abren, aunque estén en cero."""
    out = []
    orders = Order.objects.filter(status__in=Order.LIVE).select_related('table__room', 'waiter').prefetch_related(
        Prefetch('lines', Line.objects.select_related('promo').prefetch_related('promo__products')))
    for order in orders:
        rows = price_order(order)
        out.append({'order': order, 'rows': [r for r in rows if r['due'] > 0], 'due': sum(r['due'] for r in rows), 'empty': not rows})
    return out


# --- Órdenes ----------------------------------------------------------------

def live_order(pk):
    order = Order.objects.select_related('table').get(pk=pk)
    if order.status not in Order.LIVE:
        raise ValueError('Este pedido ya está cerrado.')
    return order


def open_registers():
    from apps.sales.models import CashSession  # ventas depende de salón: se importa aquí para no cruzarlos
    return CashSession.open_ids()


def cash_open(register_id):
    return register_id in open_registers()


def require_cash(register):
    """Sin su caja abierta no se atiende: todo lo que se comanda debe poder cobrarse."""
    if register.pk not in open_registers():
        name = f' «{register.name}»' if Register.objects.filter(active=True).count() > 1 else ''
        raise ValueError(f'El salón está cerrado. Abre la caja{name} para poder comandar.')


def counter_register(pk=None):
    """Caja de una venta sin mesa: la elegida o, si no se indica, la única que esté abierta."""
    if pk:
        return Register.objects.get(pk=pk, active=True)
    opened = Register.objects.filter(active=True, pk__in=open_registers())
    if len(opened) > 1:
        raise ValueError('Hay varias cajas abiertas. Elige en cuál se hace la venta.')
    return opened[0] if opened else Register.main()


def open_order(user, *, table=None, guests=1, channel='barra', register=None, booking=None, **extra):
    if table:
        current = table.orders.filter(status__in=Order.LIVE).first()
        if current:
            return current
    register = (table.room.register if table else register) or Register.main()
    require_cash(register)
    if table:
        if table.cleaning:
            table.cleaning = False
            table.save(update_fields=['cleaning'])
        channel = table.room.channel
    order = Order.objects.create(table=table, register=register, guests=guests, channel=channel, waiter=user, **extra)
    if booking:
        now = timezone.now()
        booking.table, booking.order, booking.status, booking.arrived = table, order, Booking.SEATED, guests
        booking.arrived_at, booking.seated_at = booking.arrived_at or now, now
        booking.save()
        order.label, order.customer = booking.name, booking.customer
        order.save(update_fields=['label', 'customer'])
    return order


def share(total, weights):
    """Reparte un precio en proporción a `weights`, sin perder ni crear pesos."""
    weights = weights if sum(weights) else [1] * len(weights)
    base, run, given, out = sum(weights), 0, 0, []
    for w in weights:
        run += w
        out.append(total * run // base - given)
        given += out[-1]
    return out


def open_combo(combo, entry):
    """Un combo se comanda como sus productos: cada unidad va a su estación, con su nota y su cuenta, y descuenta su propia receta."""
    units, parts = combo.units(), entry.get('parts') or []
    if not combo.product.available or not combo.live(timezone.localtime()):
        raise ValueError(f'«{combo.product.name}» no está disponible en este momento.')
    if parts and sorted(to_int(p.get('product'), 'Producto') for p in parts) != sorted(p.pk for p in units):
        raise ValueError(f'«{combo.product.name}» cambió en la carta. Quítalo y vuelve a agregarlo.')
    products = {p.pk: p for p in units}
    parts = parts or [{'product': p.pk, 'note': entry.get('note'), 'seat': entry.get('seat')} for p in units]
    prices = share(combo.product.price, [products[int(p['product'])].price for p in parts])
    for _ in range(to_int(entry.get('qty', 1), 'Cantidad', 1, 20)):
        key = uuid4().hex
        for part, price in zip(parts, prices):
            yield products[int(part['product'])], {**part, 'qty': 1}, {'combo': combo.product, 'combo_key': key, 'price': price, 'later': bool(part.get('later'))}


def clean_items(raw):
    """Valida productos, cantidades y modificadores contra la carta vigente."""
    if not isinstance(raw, list) or not raw:
        raise ValueError('Agrega al menos un producto.')
    if len(raw) > 80:
        raise ValueError('El pedido es demasiado grande. Divídelo en dos envíos.')
    products = Product.objects.select_related('category', 'station').prefetch_related(*Product.ASKS).in_bulk(
        [to_int(i.get('product'), 'Producto') for i in raw])
    combos = {c.product_id: c for c in Combo.objects.filter(product__in=products).select_related('product__category').prefetch_related(
        'items__product__category', 'items__product__station', *(f'items__product__{a}' for a in Product.ASKS))}
    items, queue = [], []
    for entry in raw:
        product = products.get(int(entry['product']))
        if not product:
            raise ValueError('Un producto ya no está en la carta.')
        queue += open_combo(combos[product.pk], entry) if product.pk in combos else [(product, entry, {})]
    for product, entry, extra in queue:
        chosen = {to_int(m, 'Modificador') for m in entry.get('mods') or []}
        mods = []
        for group, options in product.asks():
            picked = [m for m in options if m.pk in chosen]
            if not group.min_choices <= len(picked) <= max(group.max_choices, 1):
                raise ValueError(f'{product.name}: revisa «{group.name}».')
            mods += picked
        if len(mods) != len(chosen):
            raise ValueError(f'{product.name}: un modificador ya no está disponible.')
        items.append({
            'product': product, 'qty': to_int(entry.get('qty', 1), 'Cantidad', 1, 99), 'mods': mods,
            'note': to_text(entry.get('note'), 'Nota', 140), 'seat': to_int(entry.get('seat') or 0, 'Comensal', 0, 60), **extra,
        })
    return items


def build_line(order, item, promos, **extra):
    product, mods = item['product'], item['mods']
    promo = None if item.get('combo') else best_promo(product, promos)  # el combo ya es un precio rebajado
    price = item.get('price', promo_price(product.price, promo)) + sum(m.price for m in mods)
    return Line(
        order=order, product=product, station=product.station, promo=promo, name=product.name, qty=item['qty'],
        price=max(0, price), mods=[{'id': m.pk, 'name': m.name, 'price': m.price} for m in mods],
        note=item['note'], seat=item['seat'], combo=item.get('combo'), combo_key=item.get('combo_key', ''), **extra,
    )


def send(order, raw_items, user, key, hold=False):
    """Envía el carrito completo en una sola operación. Repetir la misma `key` no duplica el pedido."""
    key = to_text(key, 'Identificador', 36, required=True)
    if Ticket.objects.filter(key=key).exists():
        return
    require_cash(order.register)
    items = clean_items(raw_items)
    ensure_available([(i['product'], i['qty'], i['mods']) for i in items])
    promos = live_promotions(order.channel)
    by_course = defaultdict(list)
    later = [i for i in items if i.get('later')]
    for item in items:
        if item.get('later'):
            continue
        # Bebidas salen siempre de inmediato; el resto se agrupa por tiempo solo si el garzón lo pide.
        by_course[item['product'].course if hold else 0].append(item)
    foods = [c for c in by_course if c]
    now, lines = timezone.now(), []
    for course in sorted(by_course):
        fires = not course or course == min(foods)
        ticket = Ticket.objects.create(order=order, course=course, key=key, user=user, fired_at=now if fires else None)
        lines += [build_line(order, item, promos, ticket=ticket, by=user) for item in by_course[course]]
    for item in later:  # cada unidad «para después» espera sola: el garzón la envía cuando el cliente la pide
        ticket = Ticket.objects.create(order=order, course=Ticket.LATER, key=key, user=user)
        lines.append(build_line(order, item, promos, ticket=ticket, by=user))
    Line.objects.bulk_create(lines)
    after_order_change(order)


def after_order_change(order):
    if order.status == Order.BILL:
        order.status, order.bill_at = Order.OPEN, None
        order.save(update_fields=['status', 'bill_at'])
    refresh_availability()
    Pulse.bump('kitchen')


def accept_requests(order, user):
    """El garzón confirma lo que el cliente pidió desde el QR."""
    require_cash(order.register)
    lines = list(order.lines.filter(status=Line.REQUESTED).select_related('product'))
    if not lines:
        raise ValueError('No hay pedidos del cliente por confirmar.')
    mods = Modifier.objects.in_bulk({m['id'] for l in lines for m in l.mods})
    ensure_available([(l.product, l.qty, [mods[m['id']] for m in l.mods if m['id'] in mods]) for l in lines])
    ticket = Ticket.objects.create(order=order, key=f'qr-{lines[0].pk}', user=user, fired_at=timezone.now())
    order.lines.filter(status=Line.REQUESTED).update(status=Line.SENT, ticket=ticket, by=user, created=timezone.now())
    clear_call(order)
    after_order_change(order)


def clear_call(order):
    order.call, order.call_at = '', None
    order.save(update_fields=['call', 'call_at'])


def fire_line(line):
    """Envía ahora una unidad que quedó para después."""
    require_cash(line.order.register)
    if not line.ticket or line.ticket.fired_at or line.status == Line.VOID:
        raise ValueError('Este producto ya se envió.')
    line.ticket.fired_at = timezone.now()
    line.ticket.save(update_fields=['fired_at'])
    Line.objects.filter(pk=line.pk).update(created=timezone.now())  # la espera parte ahora, no cuando se vendió el combo
    after_order_change(line.order)


def void_combo(line, reason, user):
    """El garzón corrige un combo completo: anular solo una parte dejaría el resto a precio rebajado."""
    group = list(line.order.lines.filter(combo_key=line.combo_key).exclude(status=Line.VOID))
    if any(l.status != Line.SENT or l.remake or l.paid for l in group):
        raise ValueError('Parte del combo ya está en preparación o pagada. Pídele a un supervisor que lo anule.')
    for l in group:
        void_line(l, l.qty, reason, user)


def void_line(line, qty, reason, user, seen=False):
    """Anula unidades. Si ya se prepararon, su costo pasa a merma con responsable y motivo."""
    if line.status == Line.VOID:
        raise ValueError('El producto ya estaba anulado.')
    if line.paid:
        raise ValueError('El producto ya fue pagado. Anula la venta desde Caja.')
    qty = min(qty, line.qty)
    if qty < line.qty:
        if line.consumed:
            raise ValueError('Ya se preparó: anula la línea completa o ajusta con un descuento.')
        line.qty -= qty
        line.save(update_fields=['qty'])
        # Las unidades anuladas quedan en su propia línea, para que la mesa conserve lo que se pidió.
        gone = Line.objects.get(pk=line.pk)
        gone.pk, gone._state.adding = None, True
        gone.qty, gone.status, gone.void_at, gone.void_reason, gone.void_by, gone.void_seen = qty, Line.VOID, timezone.now(), reason, user, seen
        gone.save()
    else:
        line.status, line.void_at, line.void_reason, line.void_by, line.void_seen = Line.VOID, timezone.now(), reason, user, seen
        line.save(update_fields=['status', 'void_at', 'void_reason', 'void_by', 'void_seen'])
        line.movements.filter(kind=Movement.SALE).update(kind=Movement.WASTE, reason='void', note=reason[:160], responsible=user)
    audit(user, 'Anulación', f'{line.order.title}: {qty} × {line.name} · {reason}')
    refresh_availability()
    Pulse.bump('kitchen')


def split_line(line, qty):
    """Separa `qty` unidades en su propia línea, con la parte de bodega que les corresponde."""
    if qty == line.qty:
        return line
    part = Line.objects.get(pk=line.pk)
    part.pk, part._state.adding, part.qty = None, True, qty
    part.save()
    for m in line.movements.filter(kind=Movement.SALE):
        share, at = (m.quantity * qty / line.qty).quantize(MILLI), m.at
        m.quantity -= share
        m.save(update_fields=['quantity'])
        m.pk, m._state.adding, m.quantity, m.line = None, True, share, part
        m.save()
        Movement.objects.filter(pk=m.pk).update(at=at)
    line.qty -= qty
    line.save(update_fields=['qty'])
    return part


def discard(line, reason, user, restock=False):
    """Deja la línea anulada. Lo que ya se gastó pasa a merma, salvo que vuelva intacto a bodega."""
    served = line.status == Line.SERVED
    restock = restock or line.status == Line.SENT and not line.fix
    line.status, line.returned, line.void_at, line.void_reason, line.void_by, line.void_seen = Line.VOID, served, timezone.now(), reason, user, served
    line.save()
    used = line.movements.filter(kind=Movement.SALE)
    if restock:
        for m in list(used.select_related('ingredient')):
            move(m.ingredient, Movement.SALE, -m.quantity, user, cost=m.unit_cost, note=f'Devuelto: {line.name}', line=line)
    else:
        used.update(kind=Movement.WASTE, reason='return' if served else 'void', note=reason[:160], responsible=user)


def remake_ticket(line, user):
    """Envío nuevo para reponer lo devuelto. Falla si no quedan insumos."""
    require_cash(line.order.register)
    mods = Modifier.objects.in_bulk([m['id'] for m in line.mods])
    ensure_available([(line.product, line.qty, list(mods.values()))])
    return Ticket.objects.create(order=line.order, key=f'dev-{uuid4().hex}', user=user, fired_at=timezone.now())


def grouped(line):
    """En un 2x1 o combo el precio depende de los demás productos: no se puede separar una parte."""
    return bool(line.promo_id) and line.promo.kind != Promotion.PERCENT


def net_of(line, qty):
    gross = line.price * qty
    return gross - round_div(gross * line.order.discount_pct, 100)


def return_line(line, qty, reason, user, remake=False, restock=False):
    """Devolución de algo entregado y sin pagar: deja de cobrarse y, si se pide, se envía de nuevo por el mismo precio."""
    order = line.order
    if line.status != Line.SERVED:
        raise ValueError('Solo se devuelve lo que ya se entregó. Si aún no llega a la mesa, anúlalo.')
    if line.paid_qty and grouped(line):
        raise ValueError('Es parte de una promoción a medio pagar. Cobra el resto y luego devuélvelo.')
    consume([line], user)  # si la bodega se descuenta al pagar, lo devuelto igual se gastó
    if line.paid_qty:  # se devuelven unidades sin pagar: lo pagado se queda en la línea original
        part = split_line(line, qty)
        part.paid = part.paid_qty = 0
        if line.paid_qty >= line.qty:
            line.paid = net_of(line, line.qty)
            line.save(update_fields=['paid'])
        line = part
    else:
        line = split_line(line, qty)
    discard(line, reason, user, restock)
    if remake:
        Line.objects.create(order=order, ticket=remake_ticket(line, user), product=line.product, station=line.station, promo=line.promo, name=line.name, qty=line.qty,
                            price=line.price, mods=line.mods, note=line.note, seat=line.seat, by=line.by, remake=reason, base_price=line.base_price, combo=line.combo, combo_key=line.combo_key)
        after_order_change(order)
    else:
        refresh_availability()
        Pulse.bump('kitchen')
    log_return(line, reason, user, 'se repone' if remake else 'no se cobra', restock)


def fix_line(line, qty, detail, reason, user):
    """El mismo producto vuelve a cocina o barra para un arreglo (más hielo, calentarlo). No cambia el cobro ni la bodega."""
    if line.status != Line.SERVED:
        raise ValueError('Solo se arregla lo que ya se entregó.')
    require_cash(line.order.register)
    consume([line], user)
    if qty < line.qty and line.paid_qty:  # separar algo pagado obligaría a dividir su cobro: se indica cuántas son
        detail = f'{detail[:115]} (solo {qty} de {line.qty})'
    else:
        line = split_line(line, qty)
    line.ticket = Ticket.objects.create(order=line.order, key=f'dev-{uuid4().hex}', user=user, fired_at=timezone.now())
    line.status, line.fix, line.remake = Line.SENT, True, detail
    line.created = timezone.now()  # la espera del arreglo parte de cero
    line.started_at = line.ready_at = line.served_at = None
    line.save()
    after_order_change(line.order)
    audit(user, 'Arreglo de producto', f'{line.order.title}: {qty} × {line.name} · {reason} · {detail}')


def log_return(line, reason, user, outcome, restock):
    audit(user, 'Devolución', f'{line.order.title}: {line.qty} × {line.name} · {reason} · {outcome}{" · vuelve a bodega" if restock else ""}')


def advance(lines, status, user):
    """Avanza líneas en cocina y registra tiempos. Al quedar listas se descuenta la bodega."""
    rank = [Line.SENT, Line.COOKING, Line.READY, Line.SERVED]
    now, ready = timezone.now(), []
    for line in lines:
        if line.status not in rank or rank.index(line.status) >= rank.index(status):
            continue
        if status != Line.SENT and not line.started_at:
            line.started_at = now
        if status in (Line.READY, Line.SERVED) and not line.ready_at:
            line.ready_at = now
            ready.append(line)
        if status == Line.SERVED:
            line.served_at = now
        line.status = status
        line.save(update_fields=['status', 'started_at', 'ready_at', 'served_at'])
    if ready and Config.get().consume_on == 'ready':
        consume(ready, user)


def undelivered(register):
    """Productos ya pagados que nadie marcó como entregados: seguirían en los monitores en la jornada siguiente."""
    return Line.objects.filter(order__register=register, order__status=Order.CLOSED, status__in=Line.PENDING).select_related('order__table', 'ticket', 'product')


def set_accounts(order, raw):
    """Cuentas separadas con nombre. Los productos de una cuenta eliminada vuelven a la cuenta general."""
    clean, seen = [], set()
    for row in (raw or [])[:40]:
        n = to_int(row.get('n'), 'Cuenta', 1, 60)
        if n in seen:
            raise ValueError('Hay una cuenta repetida.')
        seen.add(n)
        clean.append({'n': n, 'name': to_text(row.get('name'), 'Nombre de la cuenta', 40, True), 'pax': to_int(row.get('pax') or 1, 'Personas', 1, 60)})
    order.accounts = clean
    order.lines.exclude(seat__in=[0, *seen]).update(seat=0)
    order.members.exclude(seat__in=[0, *seen]).delete()


def release(order, status=Order.CLOSED):
    """Cierra la orden y deja la mesa en limpieza."""
    order.tickets.filter(fired_at=None).update(fired_at=timezone.now())  # lo retenido ya está pagado: cocina debe recibirlo
    order.status, order.closed_at, order.call, order.call_at = status, timezone.now(), '', None
    order.save(update_fields=['status', 'closed_at', 'call', 'call_at'])
    if order.price_requests.filter(status__in=('pending', 'granted')).update(status='cancelled', reply='La cuenta se cerró'):
        Pulse.bump('prices')
    if order.table_id:
        if status == Order.CLOSED:
            Table.objects.filter(pk=order.table_id).update(cleaning=True)
    # Una mesa abierta por error y liberada sin consumo devuelve la reserva a la lista de quienes faltan por sentar.
    seated = order.bookings.filter(status=Booking.SEATED)
    seated.update(status=Booking.DONE) if status == Order.CLOSED else seated.update(status=Booking.BOOKED, order=None, seated_at=None)
