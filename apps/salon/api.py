import socket
from collections import defaultdict
from datetime import timedelta

from django.db.models import F, Prefetch, Q
from django.utils import timezone

from apps.core.http import api, can, day_start, need, period, to_datetime, to_int, to_phone, to_text
from apps.core.models import Config, Pulse, Staff, audit
from apps.crm.models import Customer
from apps.team.services import summary

from . import services
from .models import Booking, Line, Order, Register, Room, Table

LINE_ROWS = Prefetch('lines', Line.objects.select_related('promo', 'product__category', 'ticket', 'station').prefetch_related('promo__products'))


def line_dict(row):
    line = row['line']
    return {
        'id': line.pk, 'product': line.product_id, 'name': line.name, 'qty': line.qty, 'price': line.price, 'mods': [m['name'] for m in line.mods],
        'note': line.note, 'seat': line.seat, 'status': line.status, 'net': row.get('net', 0), 'gross': row.get('gross', 0), 'due': row.get('due', 0),
        'left': line.qty - line.paid_qty, 'promo': line.promo.name if line.promo_id else '', 'station': line.station.name,
        'held': bool(line.ticket and not line.ticket.fired_at), 'course': line.ticket.course if line.ticket else 0,
        'at': line.created, 'ready_at': line.ready_at, 'started_at': line.started_at, 'cook': line.product.cook_minutes,
        'area': line.station.area, 'category': line.product.category_id,
    }


def void_dict(line):
    """Producto anulado: se muestra en la comanda, pero no entra en ningún total."""
    return {'id': line.pk, 'name': line.name, 'qty': line.qty, 'amount': line.price * line.qty, 'mods': [m['name'] for m in line.mods], 'note': line.note,
            'seat': line.seat, 'reason': line.void_reason, 'at': line.void_at, 'by': line.void_by_id}


def customer_dict(customer, redeem):
    return {'id': customer.pk, 'name': customer.name, 'points': customer.points, 'nameless': customer.nameless, 'allergies': customer.allergies, 'redeem': redeem}


def order_dict(order):
    lines = list(order.lines.all())
    rows = services.price_order(order, lines)
    asked = [line_dict({'line': l}) for l in lines if l.status == Line.REQUESTED]
    gross, net = sum(r['gross'] for r in rows), sum(r['net'] for r in rows)
    return {
        'id': order.pk, 'table': order.table_id, 'title': order.title, 'label': order.label, 'channel': order.channel, 'register': order.register_id, 'status': order.status,
        'guests': order.guests, 'waiter': order.waiter_id,
        'token': order.token, 'call': order.call, 'call_at': order.call_at, 'opened_at': order.opened_at, 'bill_at': order.bill_at,
        'discount_pct': order.discount_pct, 'accounts': order.accounts,
        'customer': customer_dict(order.customer, order.redeem) if order.customer else None,
        'members': [{'seat': m.seat, **customer_dict(m.customer, m.redeem)} for m in order.members.all()],
        'lines': [line_dict(r) for r in rows], 'requests': asked, 'voided': [void_dict(l) for l in lines if l.status == Line.VOID],
        'gross': gross, 'net': net, 'due': sum(r['due'] for r in rows),
    }


def fresh(pk):
    return order_dict(Order.objects.select_related('table', 'customer').prefetch_related(LINE_ROWS, 'members__customer').get(pk=pk))


@api('floor', 'charge', 'cash')
def state(request, data):
    now = timezone.now()
    orders = Order.objects.filter(status__in=Order.LIVE).select_related('table', 'customer').prefetch_related(LINE_ROWS, 'members__customer')
    soon = Booking.objects.filter(status='booked', queue=False, at__range=(now - timedelta(minutes=30), now + timedelta(minutes=Config.get().booking_notice)))
    names = {s.user_id: s.name for s in Staff.objects.select_related('user')}
    orders = [order_dict(o) for o in orders]
    today, opened = {}, services.open_registers()
    if can(request.user, 'cash', 'finance'):
        from apps.sales.services import paid_between
        today = {'sold_today': paid_between(day_start(timezone.localdate()), now)['net'] + sum(o['due'] for o in orders)}
    shift = summary()
    return {
        **today, 'now': now, 'shift': shift, 'cash_open': bool(opened) and not shift['overdue'], 'registers': [{'id': r.pk, 'name': r.name, 'open': r.pk in opened} for r in Register.objects.filter(active=True)], 'names': names,
        'waiters': [{'id': s.user_id, 'name': s.name} for s in Staff.objects.filter(user__is_active=True).select_related('user') if 'floor' in s.caps],
        'rooms': list(Room.objects.values('id', 'name', 'channel', 'register')),
        'tables': list(Table.objects.values('id', 'room', 'number', 'shape', 'x', 'y', 'w', 'h', 'seats', 'cleaning')),
        'orders': orders,
        'bookings': [{'id': b.pk, 'table': b.table_id, 'name': b.name, 'party': b.party, 'at': b.at} for b in soon],
        'queue': Booking.objects.filter(status='booked', queue=True).count(),
    }


@api('floor', bump=('salon',), methods=('POST',))
def send(request, data):
    """Abre la mesa si hace falta y envía todo el carrito. Es la única llamada del comandero."""
    if data.get('order'):
        order = services.live_order(data['order'])
    elif data.get('table'):
        table = Table.objects.select_related('room').get(pk=data['table'])
        order = services.open_order(request.user, table=table, guests=to_int(data.get('guests') or 1, 'Comensales', 1, 60))
    else:
        previous = services.Ticket.objects.filter(key=str(data.get('key'))).first()
        order = previous.order if previous else services.open_order(
            request.user, label=to_text(data.get('label'), 'Nombre', 80, True), register=services.counter_register(data.get('register')))  # venta de mostrador
    services.send(order, data.get('items'), request.user, data.get('key'), bool(data.get('hold')))
    return fresh(order.pk)


@api('floor', bump=('salon',), methods=('POST',))
def open_table(request, data):
    table = Table.objects.select_related('room').get(pk=data.get('table'))
    existed = table.orders.filter(status__in=Order.LIVE).exists()
    order = services.open_order(request.user, table=table, guests=to_int(data.get('guests') or 1, 'Comensales', 1, 60))
    if not existed:
        order.label = to_text(data.get('label'), 'Nombre', 80) or order.label
        if data.get('waiter'):
            order.waiter_id = Staff.objects.get(user_id=data['waiter']).user_id
        order.save(update_fields=['label', 'waiter'])
    return fresh(order.pk)


@api('floor', 'charge', 'cash', bump=('salon',), methods=('POST',))
def order_action(request, data, pk, action):
    order, user = services.live_order(pk), request.user
    if action == 'bill':
        order.status, order.bill_at = (Order.BILL, timezone.now()) if order.status == Order.OPEN else (Order.OPEN, None)
        order.save(update_fields=['status', 'bill_at'])
    elif action == 'fire':
        services.require_cash(order.register)
        held = order.tickets.filter(fired_at=None).order_by('course', 'id').first()
        if not held:
            raise ValueError('No hay tiempos pendientes.')
        order.tickets.filter(fired_at=None, course=held.course).update(fired_at=timezone.now())
        Pulse.bump('kitchen')
    elif action == 'accept':
        services.accept_requests(order, user)
    elif action == 'reject':
        order.lines.filter(status=Line.REQUESTED).delete()
        services.clear_call(order)
    elif action == 'attended':
        services.clear_call(order)
    elif action == 'serve':
        need(user, 'floor')
        wanted = data.get('lines')
        lines = order.lines.filter(status=Line.READY)
        services.advance(lines.filter(pk__in=wanted) if wanted else lines, Line.SERVED, user)
        Pulse.bump('kitchen')
    elif action == 'edit':
        if 'guests' in data:
            order.guests = to_int(data['guests'], 'Comensales', 1, 60)
        if 'label' in data:
            order.label = to_text(data['label'], 'Nombre', 80)
        if data.get('waiter'):
            order.waiter_id = Staff.objects.get(user_id=data['waiter']).user_id
        if 'accounts' in data:
            services.set_accounts(order, data['accounts'])
        order.save()
        Pulse.bump('kitchen')  # los monitores muestran el nombre de la mesa y de cada cuenta
    elif action == 'assign':
        seat = to_int(data.get('seat') or 0, 'Cuenta', 0, 60)
        order.lines.filter(pk__in=data.get('lines') or [], paid=0).update(seat=seat)
    elif action == 'discount':
        need(user, 'void')
        order.discount_pct = to_int(data.get('pct'), 'Descuento', 0, 100)
        order.save(update_fields=['discount_pct'])
        audit(user, 'Descuento', f'{order.title}: {order.discount_pct}% · {to_text(data.get("reason"), "Motivo", 100, True)}')
    elif action == 'move':
        table = Table.objects.select_related('room').get(pk=data.get('table'))
        if table.orders.filter(status__in=Order.LIVE).exists():
            raise ValueError('La mesa de destino está ocupada.')
        services.require_cash(table.room.register)
        old = order.table_id
        order.table, order.channel, order.register = table, table.room.channel, table.room.register
        order.save(update_fields=['table', 'channel', 'register'])
        Table.objects.filter(pk=table.pk).update(cleaning=False)
        if old:
            Table.objects.filter(pk=old).update(cleaning=True)
        Pulse.bump('kitchen')
    elif action == 'customer':
        phone = to_phone(data.get('phone'), required=True)
        found, seat = Customer.by_phone(phone, to_text(data.get('name'), 'Nombre', 80)), data.get('seat')
        if seat is None:
            order.customer, order.redeem = found, False
            order.save(update_fields=['customer', 'redeem'])
        else:
            seat = to_int(seat, 'Cuenta', 0, 60)
            if seat not in {0, *(a['n'] for a in order.accounts)}:
                raise ValueError('Esa cuenta ya no existe. Actualiza la pantalla.')
            order.members.update_or_create(seat=seat, defaults={'customer': found, 'redeem': False})
    elif action == 'release':
        if services.totals(order)['due'] or order.lines.filter(status=Line.REQUESTED).exists():
            raise ValueError('La mesa tiene consumos por cobrar. Cóbralos o anúlalos primero.')
        empty = not order.lines.exists() and not order.sales.exists()
        services.release(order, Order.VOID if empty else Order.CLOSED)
        return {'released': True}
    else:
        raise ValueError('Acción desconocida.')
    return fresh(order.pk)


@api('floor', 'cash', 'kitchen', bump=('salon',), methods=('POST',))
def void(request, data, pk):
    line = Line.objects.select_related('order__table').get(pk=pk)
    services.live_order(line.order_id)
    # Un garzón corrige su propio envío mientras cocina no lo haya tomado; después lo hace cocina o un supervisor.
    if line.status != Line.SENT:
        need(request.user, *(('void',) if line.status == Line.SERVED else ('void', 'kitchen')))
    # Lo ya entregado, o lo que anula el propio monitor, no necesita avisarse en cocina.
    seen = line.status == Line.SERVED or bool(data.get('seen')) and can(request.user, 'kitchen')
    services.void_line(line, to_int(data.get('qty') or line.qty, 'Cantidad', 1), to_text(data.get('reason'), 'Motivo', 140, True), request.user, seen)
    return fresh(line.order_id)


@api('floor', bump=('salon',), methods=('POST',))
def table_clean(request, data, pk):
    Table.objects.filter(pk=pk).update(cleaning=False)


@api('menu', bump=('salon',), methods=('POST',))
def layout(request, data):
    """Guarda el plano completo: posiciones, mesas nuevas y editadas."""
    for row in data.get('tables') or []:
        table = Table.objects.get(pk=row['id']) if row.get('id') else Table()
        table.room_id = to_int(row.get('room'), 'Salón')
        table.number = to_text(row.get('number'), 'Número', 10, True)
        table.shape = row.get('shape', 'square')
        for field, low, high in (('x', 0, 2400), ('y', 0, 1600), ('w', 60, 500), ('h', 60, 500), ('seats', 1, 40)):
            setattr(table, field, to_int(round(float(row.get(field, getattr(table, field)))), field, low, high))
        table.full_clean()
        table.save()
    gone = Table.objects.filter(pk__in=data.get('remove') or [])
    if gone.filter(orders__status__in=Order.LIVE).exists():
        raise ValueError('No puedes eliminar una mesa ocupada.')
    gone.delete()


@api('menu', 'floor')
def table_qr(request, data):
    from apps.core.public import absolute, qr_svg
    tables = Table.objects.select_related('room')
    return {'rows': [{'number': t.number, 'room': t.room.name, 'url': (url := absolute(request, f'/m/{t.token}/')), 'svg': qr_svg(url)} for t in tables]}


@api('floor', 'charge', 'cash')
def bill_qr(request, data, pk):
    from apps.core.public import absolute, qr_svg
    order = Order.objects.get(pk=pk)
    seat = data.get('cuenta')
    if seat not in (None, '0', *(str(a['n']) for a in order.accounts)):
        raise ValueError('Esa cuenta ya no existe. Actualiza la pantalla.')
    url = absolute(request, f'/c/{order.token}/' + (f'?cuenta={seat}' if seat is not None else ''))
    return {'url': url, 'svg': qr_svg(url)}


# --- Reservas y fila ----------------------------------------------------------

def booking_dict(b):
    data = {'id': b.pk, 'queue': b.queue, 'name': b.name, 'phone': b.phone, 'party': b.party, 'at': b.at, 'minutes': b.minutes,
            'table': b.table_id, 'table_number': b.table.number if b.table else None, 'status': b.status, 'status_name': b.get_status_display(),
            'note': b.note, 'token': b.token, 'called_at': b.called_at}
    if b.queue and b.status == 'booked':
        data['ahead'], data['estimate'] = services.queue_estimate(b)
    return data


@api('floor', 'cash', bump=('salon',))
def bookings(request, data):
    if request.method == 'GET':
        start, end, *_ = period(data)
        rows = Booking.objects.select_related('table').filter(queue=False, at__gte=start, at__lt=end)
        queue = Booking.objects.select_related('table').filter(queue=True, status='booked')
        phones = [b.phone for b in rows if b.phone]
        misses = defaultdict(int)
        for phone in Booking.objects.filter(status='noshow', phone__in=phones).values_list('phone', flat=True):
            misses[phone] += 1
        return {'rows': [{**booking_dict(b), 'noshows': misses[b.phone]} for b in rows], 'queue': [booking_dict(b) for b in queue]}
    b = Booking.objects.get(pk=data['id']) if data.get('id') else Booking()
    b.queue = bool(data.get('queue', b.queue))
    b.name, b.phone = to_text(data.get('name'), 'Nombre', 80, True), to_phone(data.get('phone'))
    b.party = to_int(data.get('party'), 'Personas', 1, 60)
    b.minutes = to_int(data.get('minutes') or 90, 'Duración', 15, 600)
    b.at = timezone.now() if b.queue and not b.pk else b.at if b.queue else to_datetime(data.get('at'))
    b.note = to_text(data.get('note'), 'Nota', 160)
    b.customer = Customer.objects.filter(phone=b.phone).first() if b.phone else None
    if not b.queue:
        if data.get('table'):
            b.table = Table.objects.get(pk=data['table'])
            services.check_booking_table(b.table, b.pk, b.at, b.minutes)
        else:
            b.table = services.suggest_table(b.party, b.at, b.minutes, b.pk)
    b.save()
    return booking_dict(b)


@api('floor', 'cash', bump=('salon',), methods=('POST',))
def booking_action(request, data, pk, action):
    b = Booking.objects.select_related('table__room').get(pk=pk)
    if action == 'seat':
        table = Table.objects.select_related('room').get(pk=data['table']) if data.get('table') else b.table
        if not table:
            raise ValueError('Elige una mesa para sentar al cliente.')
        if table.orders.filter(status__in=Order.LIVE).exists():
            raise ValueError(f'La mesa {table.number} sigue ocupada.')
        b.table = table
        b.save(update_fields=['table'])
        order = services.open_order(request.user, table=table, guests=b.party)
        services.seat_booking(b, order)
        return fresh(order.pk)
    if action == 'call':
        b.called_at = timezone.now()
    elif action in ('noshow', 'cancelled'):
        b.status = action
    else:
        raise ValueError('Acción desconocida.')
    b.save()
    return booking_dict(b)


# --- Cocina ---------------------------------------------------------------------

@api('kitchen', 'floor')
def kitchen(request, data):
    """Comandas marchadas. `wait` indica cuánto retener cada plato para que la mesa salga junta."""
    now = timezone.now()
    area = data.get('area') or ''
    scope = {'station__area': area} if area in ('cocina', 'barra') else {}
    active = Line.objects.filter(
        status__in=(Line.SENT, Line.COOKING, Line.READY), ticket__fired_at__isnull=False, **scope,
    ).exclude(order__status='void').values_list('ticket_id', flat=True)
    active, related = set(active), ('ticket__user', 'order__table', 'order__customer', 'station', 'product')
    lines = list(Line.objects.filter(ticket_id__in=active, **scope).exclude(status=Line.VOID).select_related(*related))
    if scope:
        # Lo anulado se avisa solo en los monitores de producción, y espera ahí hasta que alguien confirme que lo vio.
        lines += Line.objects.filter(Q(ticket_id__in=active) | Q(void_seen=False, void_at__gte=now - timedelta(hours=12)),
                                     status=Line.VOID, void_at__gte=F('ticket__fired_at'), **scope).select_related(*related)
    tickets = {}
    for line in lines:
        ticket = tickets.setdefault(line.ticket_id, {
            'id': line.ticket_id, 'order': line.order_id, 'title': line.order.title, 'channel': line.order.channel, 'fired_at': line.ticket.fired_at,
            'waiter': (line.ticket.user.first_name or line.ticket.user.username) if line.ticket.user else 'Cliente QR',
            'allergies': line.order.customer.allergies if line.order.customer else '', 'course': line.ticket.course, 'label': line.order.label if line.order.table_id else '', 'guests': line.order.guests, 'lines': [], 'voided': [],
        })
        if line.status == Line.VOID:
            ticket['voided'].append({
                'id': line.pk, 'name': line.name, 'qty': line.qty, 'mods': [m['name'] for m in line.mods], 'note': line.note, 'station': line.station_id, 'category': line.product.category_id,
                'reason': line.void_reason, 'at': line.void_at, 'started': bool(line.started_at), 'seen': line.void_seen,
            })
            continue
        ticket['lines'].append({
            'id': line.pk, 'name': line.name, 'qty': line.qty, 'mods': [m['name'] for m in line.mods], 'note': line.note, 'seat': line.seat,
            'station': line.station_id, 'station_name': line.station.name, 'area': line.station.area, 'product': line.product_id, 'category': line.product.category_id, 'status': line.status, 'cook': line.product.cook_minutes, 'started_at': line.started_at, 'ready_at': line.ready_at,
            'food': line.product.course > 0, 'account': next((a['name'] for a in line.order.accounts if a['n'] == line.seat), ''),
        })
    for ticket in tickets.values():
        food = [l for l in ticket['lines'] if l['food']]
        longest = max((l['cook'] for l in food), default=0)
        for line in ticket['lines']:
            line['start_at'] = ticket['fired_at'] + timedelta(minutes=longest - line['cook'] if line['food'] else 0)
    return {'now': now, 'tickets': sorted(tickets.values(), key=lambda t: (t['fired_at'], t['id']))}


@api('kitchen', 'floor')
def kitchen_metrics(request, data):
    """Rendimiento del día para un monitor: tiempos por etapa, ritmo y respeto del orden de llegada."""
    now, area = timezone.now(), data.get('area') or ''
    lines = Line.objects.filter(ticket__fired_at__gte=day_start(timezone.localdate())).select_related('ticket', 'product__category')
    if area in ('cocina', 'barra'):
        lines = lines.filter(station__area=area)
    tickets, units, voided, leaders = defaultdict(list), 0, 0, defaultdict(int)
    for l in lines:
        if l.status == Line.VOID:
            voided += l.qty
            continue
        tickets[l.ticket_id].append(l)
        if l.ready_at:
            units += l.qty
            leaders[l.product.category.name] += l.qty
    mean = lambda values: round(sum(values) / len(values)) if values else None
    gap = lambda a, b: max(0, (b - a).total_seconds())
    wait, cook, pick, total, done, hour, starts = [], [], [], [], 0, 0, []
    for ls in tickets.values():
        fired, begun = ls[0].ticket.fired_at, [l.started_at for l in ls if l.started_at]
        if begun:
            wait.append(gap(fired, min(begun)))
            starts.append((min(begun), fired))
        if not all(l.ready_at for l in ls):
            continue
        ready = max(l.ready_at for l in ls)
        if begun:
            cook.append(gap(min(begun), ready))
        if all(l.served_at for l in ls):
            served = max(l.served_at for l in ls)
            pick.append(gap(ready, served))
            total.append(gap(fired, served))
            done += 1
            hour += served >= now - timedelta(hours=1)
    newest, kept = None, 0
    for _, fired in sorted(starts):
        kept += newest is None or fired >= newest
        newest = max(newest or fired, fired)
    return {'done': done, 'voided': voided, 'units': units, 'wait': mean(wait), 'cook': mean(cook), 'pick': mean(pick), 'total': mean(total), 'hour': hour,
            'fifo': round(kept / len(starts) * 100) if starts else None, 'leaders': [{'name': k, 'value': v} for k, v in sorted(leaders.items(), key=lambda x: -x[1])[:5]]}


@api('kitchen', 'floor')
def kitchen_recipe(request, data, pk):
    """Ficha técnica que consulta quien cocina, sin costos."""
    from apps.menu.models import Product
    p = Product.objects.select_related('category', 'station').prefetch_related('recipe__ingredient').get(pk=pk)
    return {'name': p.name, 'category': p.category.name, 'station': p.station.name, 'cook': p.cook_minutes, 'description': p.description, 'allergens': p.allergens,
            'image': p.image.url if p.image else '', 'rows': [{'name': r.ingredient.name, 'quantity': r.quantity, 'unit': r.ingredient.unit, 'prep': r.ingredient.is_prep} for r in p.recipe.all()]}


@api('floor', bump=('kitchen', 'salon'), methods=('POST',))
def serve(request, data):
    """Entrega en la mesa. Solo el salón la registra, y solo lo que cocina o barra ya marcaron listo."""
    ids = [to_int(i, 'Producto') for i in data.get('lines') or []]
    services.advance(Line.objects.filter(pk__in=ids, status=Line.READY).select_related('product', 'ticket'), Line.SERVED, request.user)


@api('floor', 'charge', 'cash')
def phone_qr(request, data):
    """Dirección del comandero para un teléfono de la misma red, y si ya se puede entrar por ella."""
    from apps.core.public import qr_svg
    from config.settings import local_ip
    port, base, reachable = request.get_port(), Config.get().public_url.rstrip('/'), True
    if not base and request.get_host().split(':')[0] in ('localhost', '127.0.0.1'):
        ip = local_ip()
        base = f'http://{ip}:{port}'
        try:
            socket.create_connection((ip, int(port)), .5).close()
            reachable = ip != '127.0.0.1'
        except OSError:
            reachable = False
    url = f'{base}/comandero/' if base else request.build_absolute_uri('/comandero/')
    return {'url': url, 'svg': qr_svg(url), 'open': reachable, 'port': port}


@api('kitchen', bump=('kitchen', 'salon'), methods=('POST',))
def kitchen_advance(request, data):
    status = data.get('status')
    if status not in (Line.COOKING, Line.READY):
        raise ValueError('Cocina y barra solo pueden empezar o marcar listo. La entrega la registra el salón.')
    ids = [to_int(i, 'Producto') for i in data.get('lines') or []]
    services.advance(Line.objects.filter(pk__in=ids).select_related('product', 'ticket'), status, request.user)


@api('kitchen', bump=('kitchen',), methods=('POST',))
def kitchen_seen(request, data):
    """Cocina o barra confirma que se enteró de lo anulado."""
    Line.objects.filter(pk__in=[to_int(i, 'Producto') for i in data.get('lines') or []], status=Line.VOID).update(void_seen=True)


@api('kitchen', bump=('kitchen', 'salon'), methods=('POST',))
def kitchen_undo(request, data):
    """Devuelve a preparación un plato marcado listo por error (el insumo ya descontado no se repite)."""
    Line.objects.filter(pk__in=data.get('lines') or [], status=Line.READY).update(status=Line.COOKING, ready_at=None)
