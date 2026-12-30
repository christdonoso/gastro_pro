"""Reservas: anotarlas, saber quién llegó y en qué mesa está."""
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.core.http import api, need, to_date, to_datetime, to_int, to_phone, to_text
from apps.core.models import Staff, audit
from apps.crm.models import Customer

from . import services
from .models import Booking, Order, Table

DAWN = 6  # una reserva a las 00:30 pertenece a la noche anterior
SAME_TURN = timedelta(hours=3)  # dos reservas en la misma mesa con menos separación se avisan


def booking_day(day):
    """[desde, hasta) de un día de reservas."""
    start = timezone.make_aware(datetime.combine(day, time(DAWN)))
    return start, timezone.make_aware(datetime.combine(day + timedelta(days=1), time(DAWN)))


def today():
    return (timezone.localtime() - timedelta(hours=DAWN)).date()


def close_to(at, exclude=None):
    return Booking.objects.filter(status__in=Booking.ACTIVE, table__isnull=False, at__gt=at - SAME_TURN, at__lt=at + SAME_TURN).exclude(pk=exclude)


def suggest_table(party, at, exclude=None):
    """La mesa más pequeña donde caben, sin otra reserva cercana y, si es para ahora, desocupada."""
    taken = set(close_to(at, exclude).values_list('table_id', flat=True))
    if at < timezone.now() + SAME_TURN:
        taken |= set(Order.objects.filter(status__in=Order.LIVE, table__isnull=False).values_list('table_id', flat=True))
    return Table.objects.filter(seats__gte=party).exclude(pk__in=taken).order_by('seats', 'room__position', 'id').first()


def booking_dict(b, misses=None):
    return {'id': b.pk, 'name': b.name, 'phone': b.phone, 'party': b.party, 'at': b.at, 'source': b.source, 'note': b.note, 'reason': b.reason,
            'table': b.table_id, 'table_number': b.table.number if b.table else None, 'room': b.table.room.name if b.table else '',
            'status': b.status, 'status_name': b.get_status_display(), 'arrived': b.arrived, 'arrived_at': b.arrived_at, 'seated_at': b.seated_at,
            'by': b.by_id, 'created': b.created, 'noshows': (misses or {}).get(b.phone, 0)}


def save_booking(b, data, user):
    if b.pk and b.status != Booking.BOOKED:
        raise ValueError('Solo se edita una reserva que aún no se sienta.')
    b.name, b.phone = to_text(data.get('name'), 'Nombre', 80, True), to_phone(data.get('phone'))
    b.party, b.at, b.note = to_int(data.get('party'), 'Cantidad de personas', 1, 200), to_datetime(data.get('at')), to_text(data.get('note'), 'Nota', 160)
    b.source = str(data.get('source') or '')
    if b.source not in dict(Booking.SOURCES):
        raise ValueError('Elige por dónde llegó la reserva: Instagram, WhatsApp u otro canal.')
    b.customer = Customer.objects.filter(phone=b.phone).first() if b.phone else None
    b.by_id = b.by_id or user.pk
    warn = ''
    if data.get('table'):
        b.table = Table.objects.select_related('room').get(pk=data['table'])
        other = close_to(b.at, b.pk).filter(table=b.table).first()
        if other:
            warn = f'La mesa {b.table.number} también está reservada para {other.name} a las {timezone.localtime(other.at):%H:%M}.'
        elif b.table.seats < b.party:
            warn = f'La mesa {b.table.number} es para {b.table.seats} y vienen {b.party}.'
    else:
        b.table = suggest_table(b.party, b.at, b.pk)
        warn = '' if b.table else f'{b.name}: quedó sin mesa. No hay una libre para {b.party} a esa hora.'
    b.save()
    return {**booking_dict(b), 'warn': warn}


@api('floor', 'cash', bump=('salon',))
def bookings(request, data):
    if request.method == 'POST':
        if isinstance(data.get('rows'), list):  # varias reservas pegadas de una vez: se guardan todas o ninguna
            if not 0 < len(data['rows']) <= 40:
                raise ValueError('Pega entre 1 y 40 reservas.')
            out = []
            for row in data['rows']:
                try:
                    out.append(save_booking(Booking(), {**row, 'source': data.get('source')}, request.user))
                except ValueError as error:
                    raise ValueError(f'{str(row.get("name") or "Sin nombre")[:40]}: {error}') from None
            return {'rows': out}
        return save_booking(Booking.objects.get(pk=data['id']) if data.get('id') else Booking(), data, request.user)
    rows, now = Booking.objects.select_related('table__room'), today()
    view = data.get('view') or 'day'
    if view == 'next':
        rows = rows.filter(at__gte=booking_day(now)[0])[:500]
    elif view == 'past':
        rows = rows.filter(at__lt=booking_day(now)[0]).order_by('-at')[:500]
    else:
        start, end = booking_day(to_date(data.get('from')) or now)
        rows = rows.filter(at__gte=start, at__lt=end)
    rows, misses = list(rows), defaultdict(int)
    for phone in Booking.objects.filter(status=Booking.NOSHOW, phone__in={b.phone for b in rows if b.phone}).values_list('phone', flat=True):
        misses[phone] += 1
    return {'today': now, 'rows': [booking_dict(b, misses) for b in rows], 'sources': Booking.SOURCES,
            'names': {s.user_id: s.name for s in Staff.objects.select_related('user')},
            'busy': list(Order.objects.filter(status__in=Order.LIVE, table__isnull=False).values_list('table_id', flat=True)),
            'tables': [{'id': t.pk, 'number': t.number, 'seats': t.seats, 'room': t.room.name} for t in Table.objects.select_related('room')]}


@api('floor', 'cash', bump=('salon',), methods=('POST',))
def booking_action(request, data, pk, action):
    b = Booking.objects.select_related('table__room', 'order').get(pk=pk)
    waiting = b.status == Booking.BOOKED
    if action == 'arrived':  # cuántas personas van llegando
        count = to_int(data.get('count'), 'Personas que llegaron', 0, 200)
        if b.status == Booking.SEATED and b.order and b.order.status in Order.LIVE:
            count = max(1, count)
            Order.objects.filter(pk=b.order_id).update(guests=min(count, 60))
        elif not waiting:
            raise ValueError('Esta reserva ya terminó.')
        b.arrived, b.arrived_at = count, (b.arrived_at or timezone.now()) if count else None
    elif action == 'seat':
        need(request.user, 'floor', 'cash')
        if not waiting:
            raise ValueError('Esta reserva ya no está por llegar. Actualiza la pantalla.')
        table = Table.objects.select_related('room').get(pk=data['table']) if data.get('table') else b.table
        if not table:
            raise ValueError('Elige una mesa para sentar al cliente.')
        if table.orders.filter(status__in=Order.LIVE).exists():
            raise ValueError(f'La mesa {table.number} sigue ocupada.')
        guests = to_int(data.get('arrived') or b.arrived or b.party, 'Personas que llegaron', 1, 60)
        from .api import fresh
        return fresh(services.open_order(request.user, table=table, guests=guests, booking=b).pk)
    elif action == 'table':
        if not waiting:
            raise ValueError('La mesa ya está abierta: cámbiala desde su comanda.')
        b.table = Table.objects.select_related('room').get(pk=data['table']) if data.get('table') else None
    elif action in (Booking.NOSHOW, Booking.CANCELLED):
        if not waiting:
            raise ValueError('Solo se cancela una reserva que aún no se sienta.')
        b.status, b.reason = action, to_text(data.get('reason'), 'Motivo', 140)
        audit(request.user, 'Reserva cancelada' if action == Booking.CANCELLED else 'Reserva: no llegó', f'{b.name} · {timezone.localtime(b.at):%d-%m %H:%M}{" · " + b.reason if b.reason else ""}')
    elif action == 'restore':
        if b.status not in (Booking.NOSHOW, Booking.CANCELLED):
            raise ValueError('Esta reserva no está cancelada.')
        b.status, b.reason = Booking.BOOKED, ''
    else:
        raise ValueError('Acción desconocida.')
    b.save()
    return booking_dict(b)
