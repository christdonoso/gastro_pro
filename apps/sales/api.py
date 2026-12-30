from math import ceil

from django.db.models import Count, Max, Min, Prefetch, Q, Sum
from django.utils import timezone

from apps.core.http import api, can, need, period, to_int, to_text
from apps.core.models import Staff, audit
from apps.crm import services as loyalty
from apps.salon.api import fresh
from apps.salon.models import Line, Order, Register, Room
from apps.salon.services import live_order, open_sales, totals, undelivered
from apps.team import services as team

from . import services
from .models import CashMove, CashSession, Payment, Refund, Sale, SaleLine, TipPayout


@api('charge', 'cash', bump=('salon', 'kitchen'), methods=('POST',))
def checkout(request, data, pk):
    order = Order.objects.select_related('table', 'customer').get(pk=pk)
    previous = Sale.objects.filter(key=str(data.get('key'))).first()
    if not previous:
        live_order(pk)
    sale = previous or services.checkout(order, data, request.user)
    order.refresh_from_db()
    return {'sale': sale.pk, 'total': sale.total, 'earned': sale.points_earned, 'closed': order.status == Order.CLOSED,
            'order': fresh(order.pk) if order.status in Order.LIVE else None, 'token': order.token, 'closing': {**services.closing(order), 'reviews': services.opinions(order)} if order.status == Order.CLOSED else None}


@api('floor', 'charge', 'cash', 'crm', methods=('GET',))
def notices(request, data):
    return services.notices(request.user, can(request.user, 'crm'))


@api('floor', methods=('GET',))
def my_shift(request, data):
    return services.my_shift(request.user)


@api('charge', 'cash')
def coupon(request, data):
    order = Order.objects.select_related('customer').get(pk=data.get('order'))
    seat = data.get('seat')
    customer, _ = loyalty.payer(order, {int(seat)} if str(seat or '').isdigit() else set())
    found = services.check_coupon(data.get('code', ''), customer)
    return {'code': found.code, 'kind': found.kind, 'value': found.value}


DETAIL = Prefetch('lines', SaleLine.objects.select_related('line__station'))
LIMIT = 500


def with_detail(sales):
    return sales.select_related('waiter', 'customer', 'session__register', 'order__table__room', 'order__waiter', 'order__register').prefetch_related('payments', 'refunds__user', DETAIL, 'order__members__customer')


def returnable(sale, row):
    """Lo que necesita la ficha para ofrecer la devolución de un producto pagado."""
    line = row.line
    if sale.voided_at or sale.session.closed_at or not line or line.status == Line.VOID or line.paid_qty < line.qty:
        return {'line': None}
    return {'line': line.pk, 'units': min(line.qty, max(1, ceil(row.qty))), 'served': line.status == Line.SERVED, 'area': line.station.area}


def sale_row(s):
    names, accounts = dict(Payment.METHODS), {a['n']: a['name'] for a in s.order.accounts}
    seats = {l.line.seat if l.line else 0 for l in s.lines.all()}
    who = [accounts[n] for n in sorted(seats) if n in accounts] if len(seats) <= len(accounts) else []
    return {'id': s.pk, 'visit': s.order_id, 'at': s.at, 'label': s.label, 'who': ', '.join(who) or (s.customer.name if s.customer else ''), 'channel': s.get_channel_display(),
            'net': s.net, 'discount': s.discount, 'tip': s.tip, 'total': s.total, 'waiter': person(s.waiter), 'waiter_id': s.waiter_id, 'register': s.session.register.name,
            'state': 'void' if s.voided_at else 'paid', 'voided': bool(s.voided_at), 'void_reason': s.void_reason, 'can_void': not s.session.closed_at,
            'room': s.order.table.room.name if s.order.table else '', 'payments': [{'id': p.method, 'method': names[p.method], 'amount': p.amount} for p in s.payments.all()],
            'lines': [{'name': l.name, 'qty': l.qty, 'amount': l.amount, **returnable(s, l)} for l in s.lines.all()],
            'refunds': [{'name': r.name, 'qty': r.qty, 'amount': r.amount, 'tip': r.tip, 'reason': r.reason, 'by': person(r.user), 'at': r.at,
                         'methods': [names[m['method']] for m in r.methods]} for r in s.refunds.all()]}


@api('cash', 'finance')
def sales(request, data):
    start, end, first, last = period(data)
    rows = Sale.objects.filter(at__gte=start, at__lt=end)
    paid = rows.filter(voided_at=None)
    agg = paid.aggregate(s=Sum('subtotal'), d=Sum('discount'), t=Sum('tip'), n=Count('id'))
    methods = {r['method']: r['t'] for r in Payment.objects.filter(sale__in=paid).order_by().values('method').annotate(t=Sum('amount'))}
    names, today = dict(Payment.METHODS), start <= timezone.now() < end
    live = open_sales() if today else []  # lo comandado y no cobrado pertenece a hoy
    orders = list(rows.order_by().values('order').annotate(last=Max('id')).order_by('-last').values_list('order', flat=True)[:LIMIT + 1])
    shown = list(with_detail(rows.filter(order__in=orders[:LIMIT])))  # el límite nunca parte una mesa por la mitad
    return {
        'summary': {'net': (agg['s'] or 0) - (agg['d'] or 0), 'open': sum(x['due'] for x in live), 'live': today, 'discount': agg['d'] or 0, 'tips': agg['t'] or 0, 'count': agg['n'],
                    'visits': paid.order_by().values('order').distinct().count(), 'guests': services.people(paid)[()], 'methods': [{'id': k, 'name': names[k], 'value': v} for k, v in methods.items()]},
        'visits': services.visits(shown, live), 'rows': [sale_row(s) for s in shown], 'limited': len(orders) > LIMIT,
        'shift': {'day': first, 'since': CashSession.objects.filter(closed_at=None).aggregate(v=Min('opened_at'))['v']} if today and first == last else None,
    }


@api('cash', bump=('sales',), methods=('POST',))
def sale_action(request, data, pk, action):
    sale = Sale.objects.select_related('session', 'order', 'customer', 'coupon').get(pk=pk)
    if action == 'void':
        need(request.user, 'void')
        services.void_sale(sale, data.get('reason'), request.user)
    else:
        raise ValueError('Acción desconocida.')


def pick_register(data):
    if data.get('register'):
        return Register.objects.get(pk=data['register'], active=True)
    rows = list(Register.objects.filter(active=True)[:2]) or [Register.main()]
    if len(rows) > 1:
        raise ValueError('Elige la caja.')
    return rows[0]


def person(user):
    return (user.first_name or user.username) if user else ''


def open_accounts(register):
    """Cuentas que impiden cerrar la caja."""
    return [{'id': o.pk, 'table': o.table_id, 'title': o.title, 'name': o.label if o.table_id else '', 'waiter': person(o.waiter), 'due': totals(o)['due']}
            for o in Order.objects.filter(status__in=Order.LIVE, register=register).select_related('table', 'waiter')]


def undelivered_orders(register):
    """Pedidos pagados sin entregar: también impiden cerrar la caja."""
    out = {}
    for l in undelivered(register):
        o = l.order
        out.setdefault(o.pk, {'id': o.pk, 'title': o.title, 'name': o.label if o.table_id else '', 'closed_at': o.closed_at, 'lines': []})['lines'].append(
            {'name': l.name, 'qty': l.qty, 'state': l.get_status_display() if l.ticket and l.ticket.fired_at else 'Sin marchar'})
    return list(out.values())


def sold(sales):
    a = sales.filter(voided_at=None).aggregate(s=Sum('subtotal'), d=Sum('discount'), t=Sum('tip'))
    net, tip = (a['s'] or 0) - (a['d'] or 0), a['t'] or 0
    return {'net': net, 'tip': tip, 'total': net + tip}


def refunded(session):
    a = Refund.objects.filter(sale__session=session).aggregate(a=Sum('amount'), t=Sum('tip'), n=Count('id'))
    return {'total': (a['a'] or 0) + (a['t'] or 0), 'count': a['n']}


def session_open(session, review):
    # Arqueo ciego: el monto esperado nunca se envía mientras la caja está abierta, y lo vendido solo lo ve quien supervisa.
    return {'sold': sold(session.sales) if review else None, 'refunded': refunded(session) if review else None, 'visits': session.sales.filter(voided_at=None).order_by().values('order').distinct().count(),
            'id': session.pk, 'day': session.day, 'opened_at': session.opened_at, 'opening': session.opening, 'by': person(session.opened_by),
            'sales': session.sales.filter(voided_at=None).count(), 'live': open_accounts(session.register), 'undelivered': undelivered_orders(session.register), 'moves': moves(session)}


def moves(session):
    return [{'kind': m.get_kind_display(), 'out': m.kind != CashMove.IN, 'amount': m.amount, 'note': m.note, 'at': m.at, 'by': person(m.user)} for m in session.moves.select_related('user')]


def session_row(s, review):
    return {'id': s.pk, 'register': s.register.name, 'day': s.day, 'opened_at': s.opened_at, 'closed_at': s.closed_at, 'by': person(s.closed_by), 'counted': s.counted, 'note': s.note,
            'expected': s.expected if review else None, 'difference': s.counted - s.expected if review else None,
            'tips': [{'id': t.pk, 'name': t.name, 'pool': t.get_pool_display(), 'amount': t.amount, 'bonus': t.bonus, 'paid': bool(t.paid_at)} for t in s.tips.all()]}


@api('cash', bump=('sales', 'salon'))
def cash(request, data):
    if request.method == 'POST':
        action, register = data.get('action'), pick_register(data)
        session = CashSession.current(register)
        if action == 'open':
            if session:
                raise ValueError('La caja ya está abierta.')
            team.require_lists('open')
            CashSession.objects.create(register=register, opened_by=request.user, opening=to_int(data.get('opening') or 0, 'Fondo inicial', 0, 10**8))
        elif not session:
            raise ValueError('La caja está cerrada.')
        elif action == 'move':
            if data.get('kind') not in dict(CashMove.KINDS):
                raise ValueError('Selecciona el tipo de movimiento.')
            CashMove.objects.create(session=session, kind=data['kind'], amount=to_int(data.get('amount'), 'Monto', 1, 10**8), note=to_text(data.get('note'), 'Motivo', 140, True), user=request.user)
        elif action == 'settle':
            services.settle(register, data.get('order'), request.user)
        elif action == 'close':
            if CashSession.open_ids() == {register.pk}:  # con otra caja abierta el local sigue funcionando
                team.require_lists('close')
            services.close_session(session, to_int(data.get('counted'), 'Efectivo contado', 0, 10**9), to_text(data.get('note'), 'Nota', 200), request.user)
        else:
            raise ValueError('Acción desconocida.')
    review = can(request.user, 'void', 'finance')
    *_, first, last = period(data, '30d')
    closed = CashSession.objects.filter(day__range=(first, last)).exclude(closed_at=None).select_related('register', 'closed_by').prefetch_related('tips')
    if review:
        ok = {'filter': Q(sales__voided_at=None), 'default': 0}
        closed = closed.annotate(sub=Sum('sales__subtotal', **ok), off=Sum('sales__discount', **ok), tip=Sum('sales__tip', **ok))
    current = {s.register_id: s for s in CashSession.objects.filter(closed_at=None).select_related('register', 'opened_by')}
    Register.main()
    return {'registers': [{'id': r.pk, 'name': r.name, 'rooms': [x.name for x in r.rooms.all()], 'session': session_open(current[r.pk], review) if r.pk in current else None}
                          for r in Register.objects.filter(active=True).prefetch_related('rooms')],
            'history': [{**session_row(s, review), 'sold': {'net': s.sub - s.off, 'tip': s.tip, 'total': s.sub - s.off + s.tip} if review else None} for s in closed[:300]]}


@api('cash', methods=('GET',))
def cash_detail(request, data, pk):
    """Desglose de un turno de caja ya cerrado, con las listas de apertura y cierre que se firmaron."""
    from apps.team.api import run_dict
    from apps.team.models import ChecklistRun
    s = CashSession.objects.select_related('register', 'opened_by', 'closed_by').prefetch_related('tips').get(pk=pk)
    if not s.closed_at:
        raise ValueError('La caja sigue abierta. El desglose aparece al cerrarla.')
    review = can(request.user, 'void', 'finance')
    paid = s.sales.filter(voided_at=None)
    agg = paid.aggregate(s=Sum('subtotal'), d=Sum('discount'), t=Sum('tip'), n=Count('id'))
    rows = list(with_detail(s.sales.all())) if review else []
    names = dict(Payment.METHODS)
    methods = Payment.objects.filter(sale__in=paid).order_by().values('method').annotate(t=Sum('amount'), n=Count('id')) if review else []
    start, previous = team.workday(s)
    runs = [*team.opening_runs(start, previous).filter(at__lte=s.closed_at).select_related('checklist', 'user'),
            *ChecklistRun.objects.filter(checklist__moment='close', at__gte=start, at__lte=s.closed_at).select_related('checklist', 'user')]
    return {**session_row(s, review), 'opened_by': person(s.opened_by), 'opening': s.opening, 'moves': moves(s), 'count': agg['n'],
            'net': (agg['s'] or 0) - (agg['d'] or 0) if review else None, 'tip_total': agg['t'] or 0, 'discount': agg['d'] or 0, 'voided': s.sales.exclude(voided_at=None).count(), 'refunded': refunded(s),
            'methods': [{'name': names[m['method']], 'value': m['t'], 'count': m['n']} for m in methods],
            'visits': services.visits(rows), 'rows': [sale_row(r) for r in rows], 'lists': [run_dict(r) for r in runs]}


@api('admin', bump=('sales', 'salon'))
def registers(request, data):
    """Cajas del local. Cada salón pertenece a una; los que no se asignan quedan en la principal."""
    main, opened = Register.main(), CashSession.open_ids()
    if request.method == 'POST':
        row = Register.objects.get(pk=data['id']) if data.get('id') else Register()
        row.name, active = to_text(data.get('name'), 'Nombre', 60, True), bool(data.get('active', True))
        if row.pk and not active:
            if row.pk == main.pk:
                raise ValueError('La caja principal no se puede desactivar.')
            if row.pk in opened:
                raise ValueError('Cierra la caja antes de desactivarla.')
        row.active = active
        row.full_clean()
        row.save()
        if row.pk != main.pk and ('rooms' in data or not active):
            wanted = {to_int(v, 'Salón') for v in data.get('rooms') or []} if active else set()
            for room in Room.objects.all():
                target = row.pk if room.pk in wanted else main.pk if room.register_id == row.pk else room.register_id
                if target == room.register_id:
                    continue
                if Order.objects.filter(table__room=room, status__in=Order.LIVE).exists():
                    raise ValueError(f'«{room.name}» tiene cuentas abiertas. Cóbralas antes de cambiarlo de caja.')
                Room.objects.filter(pk=room.pk).update(register=target)
        audit(request.user, 'Caja configurada', f'{row.name} · {"activa" if active else "inactiva"}')
    return {'rooms': list(Room.objects.values('id', 'name')),
            'rows': [{'id': r.pk, 'name': r.name, 'active': r.active, 'main': r.pk == main.pk, 'open': r.pk in opened, 'rooms': [x.pk for x in r.rooms.all()]}
                     for r in Register.objects.prefetch_related('rooms')]}


@api('cash', bump=('sales',), methods=('POST',))
def pay_tip(request, data, pk):
    payout = TipPayout.objects.get(pk=pk)
    payout.paid_at = None if payout.paid_at else timezone.now()
    payout.save(update_fields=['paid_at'])


@api()
def my_tips(request, data):
    """Transparencia: cada persona ve sus propias propinas y bonos."""
    rows = TipPayout.objects.filter(user=request.user).select_related('session').order_by('-id')[:30]
    live = Sale.objects.filter(session__closed_at=None, voided_at=None, waiter=request.user).aggregate(t=Sum('tip'))['t'] or 0
    return {'live': live, 'rows': [{'date': t.session.opened_at, 'amount': t.amount, 'bonus': t.bonus, 'paid': bool(t.paid_at)} for t in rows]}


@api('cash', 'finance', methods=('GET',))
def ticket(request, data, pk):
    """Reimpresión del detalle de cualquier venta, sin el límite de 24 horas del enlace del cliente."""
    from apps.core.public import order_pdf
    sale = Sale.objects.select_related('order__table').prefetch_related('lines__line').get(pk=pk)
    if data.get('mesa'):  # la cuenta completa de la visita
        return order_pdf(sale.order)
    seats = {l.line.seat if l.line else None for l in sale.lines.all()}
    seat = seats.pop() if len(seats) == 1 and sale.order.accounts else None  # si se cobró una sola cuenta, solo se imprime esa
    return order_pdf(sale.order, seat)


@api('cash', 'finance', methods=('GET',))
def tips(request, data):
    """Propinas por garzón: recaudado en el período y reparto de los cierres."""
    start, end, first, last = period(data, 'month')
    names = {s.user_id: s.name for s in Staff.objects.select_related('user')}
    done = Sale.objects.filter(voided_at=None, at__gte=start, at__lt=end)
    guests = services.people(done, 'waiter')
    rows = done.values('waiter').annotate(tip=Sum('tip'), sales=Sum('subtotal'), off=Sum('discount'), n=Count('id')).order_by('-tip')
    paid = TipPayout.objects.filter(session__day__range=(first, last))
    return {'rows': [{'name': names.get(r['waiter'], 'Sin garzón'), 'tip': r['tip'] or 0, 'net': r['sales'] - r['off'], 'count': r['n'], 'guests': guests[(r['waiter'],)],
                      'pct': round((r['tip'] or 0) / (r['sales'] - r['off']) * 100, 1) if r['sales'] > r['off'] else 0} for r in rows],
            'pending': paid.filter(paid_at=None).aggregate(t=Sum('amount'))['t'] or 0, 'paid': paid.exclude(paid_at=None).aggregate(t=Sum('amount'))['t'] or 0}
