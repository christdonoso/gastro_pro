from collections import defaultdict
from datetime import timedelta

from django.db.models import Prefetch, Q
from django.utils import timezone

from apps.core.http import to_int, to_text
from apps.core.models import Config, Pulse, audit
from apps.menu.models import Modifier, Product, Promotion
from apps.stock.models import Movement
from apps.stock.services import consume, ensure_available, refresh_availability
from apps.team.services import overdue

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
        gross = line.price * line.qty
        net = gross - off[line.pk]
        net -= round_div(net * order.discount_pct, 100)
        rows.append({'line': line, 'gross': gross, 'net': net, 'due': max(0, net - line.paid)})
    return rows


def totals(order, lines=None):
    rows = price_order(order, lines)
    gross, net = sum(r['gross'] for r in rows), sum(r['net'] for r in rows)
    return {'gross': gross, 'discount': gross - net, 'net': net, 'due': sum(r['due'] for r in rows)}


def open_sales():
    """Lo comandado que aún no se cobra, por pedido. Se suma a la venta del día desde que se envía."""
    out = []
    orders = Order.objects.filter(status__in=Order.LIVE).select_related('table__room', 'waiter').prefetch_related(
        Prefetch('lines', Line.objects.select_related('promo').prefetch_related('promo__products')))
    for order in orders:
        rows = [r for r in price_order(order) if r['due'] > 0]
        if rows:
            out.append({'order': order, 'rows': rows, 'due': sum(r['due'] for r in rows)})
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
    return register_id in open_registers() and not overdue()


def require_cash(register):
    """Sin su caja abierta no se atiende: todo lo que se comanda debe poder cobrarse."""
    if register.pk not in open_registers():
        name = f' «{register.name}»' if Register.objects.filter(active=True).count() > 1 else ''
        raise ValueError(f'El salón está cerrado. Abre la caja{name} para poder comandar.')
    if overdue():
        raise ValueError('La jornada anterior sigue abierta. Cobra lo pendiente, completa las listas de cierre y cierra la caja para comenzar la de hoy.')


def counter_register(pk=None):
    """Caja de una venta sin mesa: la elegida o, si no se indica, la única que esté abierta."""
    if pk:
        return Register.objects.get(pk=pk, active=True)
    opened = Register.objects.filter(active=True, pk__in=open_registers())
    if len(opened) > 1:
        raise ValueError('Hay varias cajas abiertas. Elige en cuál se hace la venta.')
    return opened[0] if opened else Register.main()


def open_order(user, *, table=None, guests=1, channel='barra', register=None, **extra):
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
    if table:
        now = timezone.now()
        booking = table.bookings.filter(
            status=Booking.BOOKED, queue=False, at__range=(now - timedelta(minutes=60), now + timedelta(minutes=30)),
        ).first()
        if booking and not order.customer_id:
            seat_booking(booking, order)
    return order


def seat_booking(booking, order):
    booking.status = Booking.SEATED
    booking.save(update_fields=['status'])
    order.label, order.guests, order.customer = booking.name, booking.party, booking.customer
    order.save(update_fields=['label', 'guests', 'customer'])


def clean_items(raw):
    """Valida productos, cantidades y modificadores contra la carta vigente."""
    if not isinstance(raw, list) or not raw:
        raise ValueError('Agrega al menos un producto.')
    if len(raw) > 80:
        raise ValueError('El pedido es demasiado grande. Divídelo en dos envíos.')
    products = Product.objects.select_related('category', 'station').prefetch_related('groups__options').in_bulk(
        [to_int(i.get('product'), 'Producto') for i in raw])
    items = []
    for entry in raw:
        product = products.get(int(entry['product']))
        if not product:
            raise ValueError('Un producto ya no está en la carta.')
        chosen = {to_int(m, 'Modificador') for m in entry.get('mods') or []}
        mods = []
        for group in product.groups.all():
            picked = [m for m in group.options.all() if m.pk in chosen]
            if not group.min_choices <= len(picked) <= max(group.max_choices, 1):
                raise ValueError(f'{product.name}: revisa «{group.name}».')
            mods += picked
        if len(mods) != len(chosen):
            raise ValueError(f'{product.name}: un modificador ya no está disponible.')
        items.append({
            'product': product, 'qty': to_int(entry.get('qty', 1), 'Cantidad', 1, 99), 'mods': mods,
            'note': to_text(entry.get('note'), 'Nota', 140), 'seat': to_int(entry.get('seat') or 0, 'Comensal', 0, 60),
        })
    return items


def build_line(order, item, promos, **extra):
    product, mods = item['product'], item['mods']
    promo = best_promo(product, promos)
    price = promo_price(product.price, promo) + sum(m.price for m in mods)
    return Line(
        order=order, product=product, station=product.station, promo=promo, name=product.name, qty=item['qty'],
        price=max(0, price), mods=[{'id': m.pk, 'name': m.name, 'price': m.price} for m in mods],
        note=item['note'], seat=item['seat'], **extra,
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
    for item in items:
        # Bebidas salen siempre de inmediato; el resto se agrupa por tiempo solo si el garzón lo pide.
        by_course[item['product'].course if hold else 0].append(item)
    foods = [c for c in by_course if c]
    now, lines = timezone.now(), []
    for course in sorted(by_course):
        fires = not course or course == min(foods)
        ticket = Ticket.objects.create(order=order, course=course, key=key, user=user, fired_at=now if fires else None)
        lines += [build_line(order, item, promos, ticket=ticket, by=user) for item in by_course[course]]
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
    order.status, order.closed_at, order.call, order.call_at = status, timezone.now(), '', None
    order.save(update_fields=['status', 'closed_at', 'call', 'call_at'])
    if order.table_id:
        if status == Order.CLOSED:
            Table.objects.filter(pk=order.table_id).update(cleaning=True)
        order.table.bookings.filter(status=Booking.SEATED).update(status=Booking.DONE)


# --- Reservas y fila ----------------------------------------------------------

def suggest_table(party, at, minutes, exclude=None):
    """Mesa más pequeña que calza y está libre durante toda la reserva."""
    end = at + timedelta(minutes=minutes)
    clash = {
        b.table_id for b in Booking.objects.filter(
            status__in=(Booking.BOOKED, Booking.SEATED), queue=False, table__isnull=False,
            at__lt=end, at__gt=at - timedelta(hours=12),
        ).exclude(pk=exclude) if b.at + timedelta(minutes=b.minutes) > at
    }
    turn = timedelta(minutes=Config.get().turn_minutes)
    for order in Order.objects.filter(status__in=Order.LIVE, table__isnull=False):
        if max(order.opened_at + turn, timezone.now()) > at:
            clash.add(order.table_id)
    return Table.objects.filter(seats__gte=party).exclude(pk__in=clash).order_by('seats', 'room__position', 'id').first()


def check_booking_table(table, booking_id, at, minutes):
    end = at + timedelta(minutes=minutes)
    for other in table.bookings.filter(status=Booking.BOOKED, queue=False, at__lt=end).exclude(pk=booking_id):
        if other.at + timedelta(minutes=other.minutes) > at:
            raise ValueError(f'La mesa {table.number} ya está reservada a nombre de {other.name} a esa hora.')


def queue_estimate(entry):
    """Minutos estimados según las mesas que calzan y cuánto llevan ocupadas."""
    ahead = Booking.objects.filter(queue=True, status=Booking.BOOKED).filter(
        Q(at__lt=entry.at) | Q(at=entry.at, pk__lt=entry.pk)).count()
    turn, now = Config.get().turn_minutes, timezone.now()
    waits = []
    for table in Table.objects.filter(seats__gte=entry.party).prefetch_related('orders'):
        order = next((o for o in table.orders.all() if o.status in Order.LIVE), None)
        waits.append(max(5, turn - int((now - order.opened_at).total_seconds() // 60)) if order else (5 if table.cleaning else 0))
    waits.sort()
    if not waits:
        return ahead, None
    return ahead, waits[ahead % len(waits)] + turn * (ahead // len(waits))
