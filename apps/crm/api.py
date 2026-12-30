import secrets
from datetime import timedelta

from django.db.models import Avg, Count, Max, Q, Sum
from django.utils import timezone

from apps.core.http import api, to_int, to_text
from apps.core.models import Config
from apps.sales.models import SaleLine

from .models import Coupon, Customer, Survey
from .services import member_of

SEGMENTS = {'all': 'Todos', 'frequent': 'Frecuentes', 'inactive': 'Inactivos', 'birthday': 'Cumpleaños del mes', 'new': 'Nuevos'}


def annotated():
    recent = timezone.now() - timedelta(days=60)
    ok = Q(sales__voided_at=None)
    return Customer.objects.annotate(
        visits=Count('sales__order', filter=ok, distinct=True), recent=Count('sales__order', filter=ok & Q(sales__at__gte=recent), distinct=True),
        spent=Sum('sales__subtotal', filter=ok), saved=Sum('sales__discount', filter=ok), last=Max('sales__at', filter=ok))


def segment(rows, name):
    now = timezone.now()
    if name == 'frequent':
        return rows.filter(recent__gte=3)
    if name == 'inactive':
        return rows.filter(last__lt=now - timedelta(days=45))
    if name == 'birthday':
        return rows.filter(birthday__month=timezone.localdate().month)
    if name == 'new':
        return rows.filter(created__gte=now - timedelta(days=30))
    return rows


@api('crm', 'floor')
def customers(request, data):
    rows = segment(annotated(), data.get('segment'))
    if data.get('q'):
        rows = rows.filter(Q(name__icontains=data['q']) | Q(phone__contains=''.join(filter(str.isdigit, data['q'])) or '~'))
    return {'segments': SEGMENTS, 'rows': [{
        'id': c.pk, 'name': c.name, 'phone': c.phone, 'email': c.email, 'birthday': c.birthday, 'allergies': c.allergies, 'notes': c.notes, 'marketing': c.marketing,
        'points': c.points, 'visits': c.visits, 'spent': (c.spent or 0) - (c.saved or 0), 'last': c.last} for c in rows.order_by('-last', 'name')[:300]]}


@api('crm', 'floor')
def customer(request, data, pk):
    c = annotated().get(pk=pk)
    lines = SaleLine.objects.filter(sale__customer=c, sale__voided_at=None)
    return {'id': c.pk, 'name': c.name, 'phone': c.phone, 'birthday': c.birthday, 'allergies': c.allergies, 'notes': c.notes, 'points': c.points, 'visits': c.visits,
            'spent': (c.spent or 0) - (c.saved or 0), 'last': c.last, 'favorites': list(lines.values('name').annotate(n=Sum('qty')).order_by('-n')[:5]),
            'history': [{'at': s.at, 'label': s.label, 'total': s.net} for s in c.sales.filter(voided_at=None)[:15]],
            'coupons': [{'code': k.code, 'kind': k.kind, 'value': k.value, 'expires': k.expires, 'used': k.uses >= k.max_uses} for k in c.coupons.all()[:10]],
            'noshows': c.bookings.filter(status='noshow').count()}


@api('crm', bump=('crm',), methods=('POST',))
def campaign(request, data):
    """Crea un cupón personal para cada cliente del segmento que aceptó recibir promociones."""
    name = data.get('segment')
    if name not in SEGMENTS:
        raise ValueError('Selecciona un segmento.')
    kind = data.get('kind') if data.get('kind') in ('percent', 'amount') else 'percent'
    value = to_int(data.get('value'), 'Valor', 1, 100 if kind == 'percent' else 10**6)
    expires = timezone.localdate() + timedelta(days=to_int(data.get('days') or 30, 'Vigencia', 1, 365))
    title = to_text(data.get('campaign'), 'Nombre de la campaña', 60, True)
    people = list(segment(annotated(), name).filter(marketing=True)[:500])
    if not people:
        raise ValueError('Ningún cliente de ese segmento ha aceptado recibir promociones.')
    text, config = to_text(data.get('message'), 'Mensaje', 400), Config.get()
    out = []
    for c in people:
        coupon = Coupon.objects.create(code=f'{secrets.token_hex(3).upper()}', kind=kind, value=value, customer=c, expires=expires, campaign=title)
        gift = f'{value}%' if kind == 'percent' else f'${value:,}'.replace(',', '.')
        out.append({'name': c.name, 'phone': c.phone, 'code': coupon.code,
                    'text': f'Hola {c.name.split()[0]}, {text or f"en {config.restaurant_name} te extrañamos."} Usa el código {coupon.code} y obtén {gift} de descuento hasta el {expires:%d-%m-%Y}.'})
    return {'rows': out}


def opinion_by(survey):
    member = member_of(survey.order, survey.seat)
    return member.customer if member else survey.order.customer


@api('crm', bump=('crm',))
def surveys(request, data):
    if request.method == 'POST':
        Survey.objects.filter(pk=data.get('id')).update(resolved=True)
        return None
    rows = Survey.objects.select_related('order__customer', 'order__table', 'order__waiter').prefetch_related('order__members__customer')
    last = rows.filter(at__gte=timezone.now() - timedelta(days=30))
    people = {s.pk: opinion_by(s) for s in rows[:100]}
    return {'google': bool(Config.get().review_url), 'average': last.aggregate(a=Avg('rating'))['a'], 'count': last.count(), 'dist': [last.filter(rating=n).count() for n in range(1, 6)],
            'rows': [{'id': s.pk, 'rating': s.rating, 'service': s.service, 'low': s.low, 'comment': s.comment, 'at': s.at, 'resolved': s.resolved, 'title': s.order.title + next((f" · {a['name']}" for a in s.order.accounts if a['n'] == s.seat), ''),
                      'waiter': s.order.waiter.first_name if s.order.waiter else '', 'customer': people[s.pk].name if people[s.pk] else '',
                      'phone': people[s.pk].phone if people[s.pk] else ''} for s in rows[:100]]}
