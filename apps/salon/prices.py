"""Cortesías y descuentos: se piden con un motivo y solo los aplica quien tiene permiso, o el garzón una vez que se lo dan."""
from datetime import timedelta

from django.utils import timezone

from apps.core.http import api, can, need, period, to_int, to_text
from apps.core.models import audit

from . import services
from .models import Line, Order, PriceRequest

GRANT_MINUTES = 15
OPEN = (PriceRequest.PENDING, PriceRequest.GRANTED)


def person(user):
    return (user.first_name or user.username) if user else ''


def request_dict(r):
    return {'id': r.pk, 'order': r.order_id, 'title': r.order.title, 'items': r.items, 'kind': r.kind, 'kind_name': r.get_kind_display(), 'value': r.value, 'reason': r.reason,
            'status': r.status, 'status_name': r.get_status_display(), 'amount': r.amount, 'user': r.user_id, 'by': person(r.user), 'decided': r.decided_by_id, 'decided_name': person(r.decided_by),
            'reply': r.reply, 'at': r.created, 'decided_at': r.decided_at, 'until': r.decided_at + timedelta(minutes=GRANT_MINUTES) if r.status == PriceRequest.GRANTED else None}


def read(order, data):
    """Valida qué se quiere rebajar, sin cambiar nada todavía."""
    kind = data.get('kind')
    if kind not in dict(PriceRequest.KINDS):
        raise ValueError('Elige si es una cortesía, un descuento o un precio especial.')
    items, lines = [], {l.pk: l for l in order.lines.select_related('promo')}
    for row in data.get('items') or []:
        line = lines.pop(to_int(row.get('line'), 'Producto'), None)
        if not line or line.status in (Line.VOID, Line.REQUESTED):
            raise ValueError('Un producto ya no está en la cuenta. Actualiza la pantalla.')
        if line.paid_qty:
            raise ValueError(f'{line.name}: ya se pagó, al menos en parte. Devuelve el dinero desde Ventas.')
        if services.grouped(line):
            raise ValueError(f'{line.name}: es parte de una promoción. Aplica el descuento a toda la cuenta.')
        base = line.price if line.base_price is None else line.base_price
        items.append({'line': line.pk, 'qty': to_int(row.get('qty') or line.qty, 'Cantidad', 1, line.qty), 'name': line.name, 'price': base})
    value = 0
    if kind == 'pct':
        value = to_int(data.get('value'), 'Descuento', 0 if not items else 1, 100)
    elif kind == 'price':
        if len(items) != 1:
            raise ValueError('El precio especial se define producto por producto.')
        value = to_int(data.get('value'), 'Precio nuevo', 0, items[0]['price'])
    return {'kind': kind, 'value': value, 'items': items, 'reason': to_text(data.get('reason'), 'Motivo', 140, True)}


def new_price(kind, value, base):
    return 0 if kind == 'free' else value if kind == 'price' else services.round_div(base * (100 - value), 100)


def apply(order, wish):
    """Cambia los precios y devuelve cuánto se dejó de cobrar."""
    before = services.totals(order)['net']
    if not wish['items']:
        order.discount_pct = 100 if wish['kind'] == 'free' else wish['value']
        order.save(update_fields=['discount_pct'])
    for item in wish['items']:
        line = services.split_line(order.lines.get(pk=item['line']), item['qty'])
        price = new_price(wish['kind'], wish['value'], item['price'])
        line.base_price, line.price = (item['price'], price) if price < item['price'] else (None, item['price'])
        line.save(update_fields=['base_price', 'price'])
    return max(0, before - services.totals(order)['net'])


def finish(record, wish, user):
    record.kind, record.value, record.items = wish['kind'], wish['value'], wish['items']
    record.amount, record.status, record.decided_at = apply(record.order, wish), PriceRequest.APPLIED, timezone.now()
    record.save()
    who = f' · pedido por {person(record.user)}' if record.user_id != user.pk else f' · con permiso de {person(record.decided_by)}' if record.decided_by_id != user.pk else ''
    audit(user, record.get_kind_display(), f'{record.order.title}: {what(record)} · {record.reason}{who}')


def what(r):
    how = {'free': 'sin costo', 'pct': f'{r.value}% menos', 'price': f'a ${r.value:,}'.replace(',', '.')}[r.kind]
    items = ', '.join(f"{i['qty']} × {i['name']}" for i in r.items)
    return f'{items or "toda la cuenta"}, {how}'


def use_grant(order, user, pk, wish):
    """El permiso vale una vez, por unos minutos y solo para los productos que se pidieron."""
    grant = order.price_requests.filter(pk=to_int(pk, 'Permiso'), status=PriceRequest.GRANTED, user=user, decided_at__gte=timezone.now() - timedelta(minutes=GRANT_MINUTES)).first()
    if not grant:
        raise ValueError('Ese permiso ya se usó o venció. Envía una nueva solicitud.')
    allowed = {i['line']: i['qty'] for i in grant.items}
    if allowed and (not wish['items'] or any(i['qty'] > allowed.get(i['line'], 0) for i in wish['items'])):
        raise ValueError(f'El permiso es solo para {what(grant).rsplit(",", 1)[0]}.')
    return grant


@api('floor', 'charge', 'price', bump=('salon', 'prices'), methods=('POST',))
def ask(request, data, pk):
    """Pide una rebaja. Con permiso propio, o usando uno recién otorgado (`grant`), se aplica de inmediato."""
    from .api import fresh
    order, user = services.live_order(pk), request.user
    wish = read(order, data)
    if can(user, 'price'):
        finish(PriceRequest(order=order, user=user, decided_by=user, reason=wish['reason']), wish, user)
    elif data.get('grant'):
        granted = use_grant(order, user, data['grant'], wish)
        granted.reason = wish['reason']
        finish(granted, wish, user)
    else:
        if order.price_requests.filter(status=PriceRequest.PENDING, user=user).count() >= 5:
            raise ValueError('Ya hay varias solicitudes esperando en esta cuenta.')
        PriceRequest.objects.create(order=order, user=user, **wish)
        return {'applied': False, 'order': fresh(order.pk)}
    return {'applied': True, 'order': fresh(order.pk)}


ROWS = PriceRequest.objects.select_related('order__table', 'user', 'decided_by')


@api('floor', 'charge', 'cash', 'price', 'finance')
def requests(request, data):
    """Lo que espera una decisión, para quien puede tomarla, y las respuestas a lo que pidió cada persona."""
    now, user = timezone.now(), request.user
    out = {'pending': [], 'mine': [request_dict(r) for r in ROWS.filter(user=user, decided_at__gte=now - timedelta(minutes=GRANT_MINUTES)).exclude(decided_by=user).exclude(status=PriceRequest.CANCELLED)]}
    if can(user, 'price'):
        for r in ROWS.filter(status=PriceRequest.PENDING, order__status__in=Order.LIVE).order_by('id'):
            due = {l.pk: l for l in r.order.lines.all()}
            out['pending'].append({**request_dict(r), 'due': services.totals(r.order)['due'], 'gone': any(due[i['line']].status == Line.VOID or due[i['line']].paid_qty or i['qty'] > due[i['line']].qty for i in r.items if i['line'] in due)})
    return out


@api('cash', 'price', 'finance')
def history(request, data):
    start, end, *_ = period(data)
    rows = [request_dict(r) for r in ROWS.filter(created__gte=start, created__lt=end)[:500]]
    done = [r for r in rows if r['status'] == PriceRequest.APPLIED]
    return {'rows': rows, 'total': sum(r['amount'] for r in done), 'count': len(done)}


@api('floor', 'charge', 'price', bump=('salon', 'prices'), methods=('POST',))
def decide(request, data, pk, action):
    user, r = request.user, ROWS.get(pk=pk)
    if action == 'cancel' and r.user_id == user.pk:
        if r.status in OPEN:
            r.status, r.reply, r.decided_at = PriceRequest.CANCELLED, 'La retiró quien la pidió', timezone.now()
            r.save()
        return request_dict(r)
    need(user, 'price')
    if r.status != PriceRequest.PENDING:
        raise ValueError(f'Esta solicitud ya fue respondida{" por " + person(r.decided_by) if r.decided_by else ""}.')
    services.live_order(r.order_id)
    r.decided_by, r.decided_at, r.reply = user, timezone.now(), to_text(data.get('reply'), 'Respuesta', 140)
    if action == 'approve':  # tal como se pidió, o con los cambios de quien autoriza
        change = {k: data[k] for k in ('kind', 'value', 'items') if k in data}
        finish(r, read(r.order, {'kind': r.kind, 'value': r.value, 'items': r.items, 'reason': r.reason, **change}), user)
    elif action in ('reject', 'grant'):
        r.status = PriceRequest.REJECTED if action == 'reject' else PriceRequest.GRANTED
        r.save()
        audit(user, 'Rebaja rechazada' if action == 'reject' else 'Permiso para editar precio', f'{r.order.title}: {what(r)} · {r.reason} · pedido por {person(r.user)}')
    else:
        raise ValueError('Acción desconocida.')
    return request_dict(r)
