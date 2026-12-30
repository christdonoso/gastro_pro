from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Count, Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.core.http import to_dec, to_int, to_text
from apps.core.models import Config, Pulse, Staff, audit
from apps.crm import services as loyalty
from apps.crm.models import Coupon, Survey
from apps.salon.models import Line, Order
from apps.salon.services import advance, after_order_change, discard, grouped, log_return, net_of, price_order, release, remake_ticket, round_div, split_line, totals, undelivered
from apps.stock.services import Kitchen, consume
from apps.team.services import business_day, day_begins

from .models import CashMove, CashSession, Payment, Refund, Sale, SaleLine, TipPayout


def session_or_fail(register):
    session = CashSession.current(register)
    if not session:
        raise ValueError('La caja está cerrada. Ábrela en Caja para poder cobrar.')
    return session


def split(total, weights):
    """Reparte pesos enteros sin perder ni crear diferencias (mayor resto)."""
    base = sum(weights)
    if total <= 0 or base <= 0:
        return [0] * len(weights)
    shares = [int(total * w // base) for w in weights]
    rest = sorted(range(len(weights)), key=lambda i: (total * weights[i]) % base, reverse=True)
    for index in rest[:total - sum(shares)]:
        shares[index] += 1
    return shares


def pick_lines(rows, data):
    """Devuelve [(fila, cantidad, monto)] según el tipo de división."""
    mode = data.get('mode', 'all')
    rows = [r for r in rows if r['line'].qty > r['line'].paid_qty]
    if mode == 'all':
        return [(r, r['line'].qty - r['line'].paid_qty, r['due']) for r in rows]
    if mode == 'equal':
        parts = to_int(data.get('parts'), 'Personas', 1, 60)
        total = sum(r['due'] for r in rows)
        target = round_div(total, parts)
        amounts = split(target, [r['due'] for r in rows])
        return [(r, r['line'].qty - r['line'].paid_qty if parts == 1 else
                 ((r['line'].qty - r['line'].paid_qty) / parts).quantize(Decimal('0.0001')), a)
                for r, a in zip(rows, amounts)]
    if mode == 'items':
        by_id, picked = {r['line'].pk: r for r in rows}, []
        for entry in data.get('items') or []:
            row = by_id.pop(to_int(entry.get('line'), 'Producto'), None)
            if not row:
                raise ValueError('Un producto ya fue pagado. Actualiza la cuenta.')
            left = row['line'].qty - row['line'].paid_qty
            qty = to_dec(entry.get('qty'), 'Cantidad', positive=True)
            if qty > left:
                raise ValueError(f'Solo quedan {left.normalize():f} × {row["line"].name} por pagar.')
            amount = row['due'] if qty == left else int(round(row['due'] * qty / left))
            picked.append((row, qty, amount))
        if not picked:
            raise ValueError('Selecciona al menos un producto.')
        return picked
    raise ValueError('Tipo de división inválido.')


def check_coupon(code, customer):
    coupon = Coupon.objects.filter(code__iexact=str(code).strip()).first()
    if not coupon or coupon.uses >= coupon.max_uses or (coupon.expires and coupon.expires < business_day()):
        raise ValueError('El cupón no existe, ya se usó o está vencido.')
    if coupon.customer_id and coupon.customer_id != getattr(customer, 'pk', None):
        raise ValueError('El cupón pertenece a otro cliente. Asocia al cliente correcto a la cuenta.')
    return coupon


def checkout(order, data, user):
    key = to_text(data.get('key'), 'Identificador', 36, required=True)
    done = Sale.objects.filter(key=key).first()
    if done:
        return done
    session, config = session_or_fail(order.register), Config.get()
    if order.lines.filter(status='requested').exists():
        raise ValueError('Hay productos pedidos por QR sin confirmar. Confírmalos o recházalos antes de cobrar.')
    rows = price_order(order)
    picked = pick_lines(rows, data)
    subtotal = sum(amount for *_, amount in picked)
    if not picked:
        raise ValueError('No hay consumos por cobrar.')

    (customer, holder), coupon, discount = loyalty.payer(order, {r['line'].seat for r, *_ in picked}), None, 0
    if data.get('coupon'):
        coupon = check_coupon(data['coupon'], customer)
        discount = min(subtotal, coupon.value if coupon.kind == 'amount' else round_div(subtotal * min(coupon.value, 100), 100))
    points = to_int(data.get('points') or 0, 'Puntos')
    if points:
        if not customer or points > customer.points:
            raise ValueError('El cliente no tiene esos puntos disponibles.')
        points = min(points, subtotal - discount)
        discount += points
    tip = to_int(data.get('tip') or 0, 'Propina', 0, 10_000_000)
    total = subtotal - discount + tip

    payments = []
    for entry in data.get('payments') or []:
        method = entry.get('method')
        if method not in dict(Payment.METHODS):
            raise ValueError('Selecciona un medio de pago válido.')
        amount = to_int(entry.get('amount'), 'Monto', 0)
        if amount:
            payments.append((method, amount))
    if sum(a for _, a in payments) != total:
        raise ValueError(f'Los pagos deben sumar exactamente ${total:,}.'.replace(',', '.'))

    net_all = sum(r['net'] for r in rows)  # sobre toda la cuenta: si se paga por partes, las personas no se cuentan dos veces
    sale = Sale.objects.create(
        order=order, session=session, key=key, channel=order.channel, label=order.title, subtotal=subtotal,
        discount=discount, tip=tip, total=total, waiter=order.waiter, customer=customer, coupon=coupon,
        guests=Decimal(order.guests * subtotal / net_all if net_all else 0).quantize(Decimal('0.001')),
        points_used=points, user=user,
    )
    kitchen, lines = Kitchen(), []
    nets = split(subtotal - discount, [amount for *_, amount in picked])
    for (row, qty, amount), net in zip(picked, nets):
        line = row['line']
        line.paid += amount
        line.paid_qty = line.qty if amount >= row['due'] and (qty + line.paid_qty) >= line.qty else line.paid_qty + qty
        line.save(update_fields=['paid', 'paid_qty'])
        lines.append(SaleLine(
            sale=sale, line=line, product=line.product, category=line.product.category.name, name=line.name, qty=qty,
            amount=amount, net_amount=net, cost=(kitchen.product_cost(line.product_id, {m['id'] for m in line.mods}) * qty).quantize(Decimal('0.01')),
            bonus=int(line.product.bonus * qty), by=line.by,
        ))
    SaleLine.objects.bulk_create(lines)
    Payment.objects.bulk_create([
        Payment(sale=sale, method=m, amount=a, fee=round(a * float(config.fees.get(m, 0)) / 100)) for m, a in payments])
    if coupon:
        coupon.uses += 1
        coupon.save(update_fields=['uses'])
    if points:
        loyalty.change(customer, -points, f'Canje venta {sale.pk}', sale)
        holder.redeem = False
        holder.save(update_fields=['redeem'])
    for member in order.members.all():  # cada cuenta con cliente propio gana lo suyo, aunque se pague todo junto
        loyalty.credit(order, member.customer, member.seat)
    if order.customer:
        loyalty.credit(order, order.customer)
    sale.refresh_from_db()
    if config.consume_on == 'paid':
        consume([r['line'] for r, *_ in picked if r['line'].paid_qty >= r['line'].qty], user)
    if all(r['line'].paid_qty >= r['line'].qty for r in rows):
        release(order)
    Pulse.bump('sales')
    return sale


def void_sale(sale, reason, user):
    if sale.voided_at:
        raise ValueError('La venta ya está anulada.')
    if sale.session.closed_at:
        raise ValueError('La caja de esa venta ya cerró: no se puede anular.')
    sale.voided_at, sale.void_reason = timezone.now(), to_text(reason, 'Motivo', 140, True)
    sale.save(update_fields=['voided_at', 'void_reason'])
    loyalty.revert(sale)
    if sale.coupon and sale.coupon.uses:
        sale.coupon.uses -= 1
        sale.coupon.save(update_fields=['uses'])
    if sale.order.status in Order.LIVE:  # pago parcial: los productos vuelven a quedar por cobrar
        for row in sale.lines.select_related('line'):
            if row.line:
                row.line.paid = max(0, row.line.paid - row.amount)
                row.line.paid_qty = max(Decimal(0), row.line.paid_qty - row.qty)
                row.line.save(update_fields=['paid', 'paid_qty'])
    audit(user, 'Venta anulada', f'#{sale.pk} · {sale.void_reason}')
    Pulse.bump('sales')


def take_rows(rows, qty, amount):
    """Separa de los cobros las unidades devueltas. Un cobro que se devuelve entero no se divide."""
    out, left = [], qty
    for row in rows:
        units = min(row.qty, left)
        if units <= 0:
            break
        left -= units
        if units == row.qty:
            out.append(row)
            amount -= row.amount
            continue
        part, money = SaleLine.objects.get(pk=row.pk), max(0, min(row.amount, amount))
        part.pk, part._state.adding, part.qty, part.amount = None, True, units, money
        part.net_amount = round_div(row.net_amount * money, row.amount) if row.amount else 0
        part.cost, part.bonus = (row.cost * units / row.qty).quantize(Decimal('0.01')), int(row.bonus * units / row.qty)
        part.save()
        row.qty -= units
        for field in ('amount', 'net_amount', 'cost', 'bonus'):
            setattr(row, field, getattr(row, field) - getattr(part, field))
        row.save()
        out.append(part)
    return out


def return_paid(line, qty, reason, user, *, remake=False, restock=False, tip=True, method='', first=None):
    """Devolución de algo ya pagado: se prepara de nuevo sin cobrar, o se devuelve el dinero y el cobro queda rebajado."""
    order, served = line.order, line.status == Line.SERVED
    if line.status == Line.VOID:
        raise ValueError('Ese producto ya estaba anulado.')
    if remake and not served:
        raise ValueError('Todavía no se entrega: no hace falta prepararlo de nuevo.')
    rows = sorted(SaleLine.objects.filter(line=line, sale__voided_at=None).select_related('sale__session'), key=lambda r: (r.sale_id != first, r.pk))
    if not rows:
        raise ValueError('El cobro de este producto ya se anuló.')
    if any(r.sale.session.closed_at for r in rows):
        raise ValueError('La caja de ese cobro ya cerró. Si devuelves dinero, regístralo como retiro de efectivo en Caja.')
    if grouped(line) and (qty < line.qty or not remake and order.lines.filter(promo=line.promo).exclude(pk=line.pk).exclude(status=Line.VOID).exists()):
        raise ValueError(f'Es parte de la promoción «{line.promo.name}» y no se puede devolver el dinero de una parte. Prepáralo de nuevo completo o anula el cobro.')
    if served:
        consume([line], user)
    if qty < line.qty:
        keep, paid = net_of(line, line.qty - qty), line.paid
        part = split_line(line, qty)
        rows = take_rows(rows, Decimal(qty), paid - keep)
        line.paid, line.paid_qty = keep, line.qty
        line.save(update_fields=['paid', 'paid_qty'])
        part.paid, part.paid_qty = sum(r.amount for r in rows), qty
        part.save(update_fields=['paid', 'paid_qty'])
        SaleLine.objects.filter(pk__in=[r.pk for r in rows]).update(line=part)
        line = part
    if remake:  # la misma línea vuelve a cocina, ya pagada; lo devuelto queda en una copia anulada
        gone = Line.objects.get(pk=line.pk)
        gone.pk, gone._state.adding, gone.paid, gone.paid_qty = None, True, 0, 0
        gone.save()
        line.movements.update(line=gone)
        discard(gone, reason, user, restock)
        line.ticket, line.status, line.remake, line.consumed = remake_ticket(line, user), Line.SENT, reason, False
        line.fix = False
        line.created, line.started_at, line.ready_at, line.served_at = timezone.now(), None, None, None
        line.save()
        out = []
    else:
        by_sale = defaultdict(list)
        for row in rows:
            by_sale[row.sale_id].append(row)
        out = [refund(Sale.objects.select_related('session', 'order', 'customer', 'coupon').get(pk=pk), part, line, reason, user, tip, method) for pk, part in by_sale.items()]
        line.paid = line.paid_qty = 0
        discard(line, reason, user, restock)
    after_order_change(order)
    log_return(line, reason, user, 'pagado, se repone' if remake else f'se devuelven ${sum(r.amount + r.tip for r in out)}', restock)
    Pulse.bump('sales')
    return out


def refund(sale, rows, line, reason, user, with_tip, method):
    """Rebaja un cobro. El dinero vuelve por el medio con que se pagó, para que la caja y las máquinas cuadren."""
    gross, net = sum(r.amount for r in rows), sum(r.net_amount for r in rows)
    before = {p.method: p.amount for p in sale.payments.all()}
    record = Refund(sale=sale, name=line.name, qty=sum(r.qty for r in rows), reason=reason, user=user)
    if not sale.lines.exclude(pk__in=[r.pk for r in rows]).exists():  # no queda nada cobrado
        record.amount, record.tip, record.methods = sale.net, sale.tip, [{'method': k, 'amount': v} for k, v in before.items()]
        void_sale(sale, reason, user)
        record.save()
        return record
    record.amount, record.tip = net, round_div(sale.tip * gross, sale.subtotal) if with_tip and sale.subtotal else 0
    left = record.amount + record.tip
    for payment in sorted(sale.payments.all(), key=lambda p: (p.method != method, -p.amount)):
        part = min(left, payment.amount)
        if not part:
            continue
        left -= part
        record.methods.append({'method': payment.method, 'amount': part})
        payment.fee = round_div(payment.fee * (payment.amount - part), payment.amount)
        payment.amount -= part
        payment.save() if payment.amount else payment.delete()
    loyalty.refund(sale, line.seat, net, round_div(sale.points_used * gross, sale.subtotal) if sale.subtotal else 0)
    sale.subtotal, sale.discount = sale.subtotal - gross, sale.discount - (gross - net)
    sale.tip, sale.total = sale.tip - record.tip, sale.total - record.amount - record.tip
    sale.save()
    SaleLine.objects.filter(pk__in=[r.pk for r in rows]).delete()
    record.save()
    return record


def clean_rut(value):
    raw = str(value).upper().replace('.', '').replace('-', '').replace(' ', '')
    body, check = raw[:-1], raw[-1:]
    if not body.isdigit() or not 6 <= len(body) <= 8:
        raise ValueError('RUT inválido.')
    total = sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(body)))
    if check != {11: '0', 10: 'K'}.get(11 - total % 11, str(11 - total % 11)):
        raise ValueError('RUT inválido: revisa el dígito verificador.')
    return f'{int(body)}-{check}'


# --- Caja ---------------------------------------------------------------------

def expected_cash(session):
    cash = Payment.objects.filter(sale__session=session, sale__voided_at=None, method='cash').aggregate(t=Sum('amount'))['t'] or 0
    moves = {r['kind']: r['t'] for r in session.moves.order_by().values('kind').annotate(t=Sum('amount'))}
    return session.opening + cash + moves.get(CashMove.IN, 0) - moves.get(CashMove.PETTY, 0) - moves.get(CashMove.WITHDRAW, 0)


def some(names):
    return ', '.join(names[:5]) + (f' y {len(names) - 5} más' if len(names) > 5 else '')


def settle(register, order_id, user):
    """Al cerrar, caja confirma que se entregó un pedido ya pagado que el salón olvidó marcar."""
    lines = list(undelivered(register).filter(order=to_int(order_id, 'Pedido')))
    if not lines:
        raise ValueError('Ese pedido ya no tiene productos por entregar.')
    advance(lines, Line.SERVED, user)
    audit(user, 'Entrega confirmada en caja', f'{lines[0].order.title}: ' + some([f'{l.qty} × {l.name}' for l in lines]))
    Pulse.bump('kitchen')


def close_session(session, counted, note, user):
    pending = [o.title for o in Order.objects.filter(status__in=Order.LIVE, register=session.register).select_related('table')]
    if pending:
        raise ValueError(f'No puedes cerrar la caja con cuentas abiertas: {some(pending)}. Cóbralas o libéralas primero.')
    forgotten = list(dict.fromkeys(l.order.title for l in undelivered(session.register)))
    if forgotten:
        raise ValueError(f'No puedes cerrar la caja con pedidos sin entregar: {some(forgotten)}. Márcalos como entregados primero.')
    session.counted, session.expected = counted, expected_cash(session)
    session.closed_at, session.closed_by, session.note = timezone.now(), user, note
    session.save()
    # Un aviso de anulación sin confirmar no debe aparecer en el monitor de la jornada siguiente.
    Line.objects.filter(order__register=session.register, status=Line.VOID, void_seen=False).update(void_seen=True)
    Pulse.bump('kitchen')
    share_tips(session)
    audit(user, 'Cierre de caja', f'{session.register.name} · Diferencia ${counted - session.expected}')


def share_tips(session):
    """Fondo del turno: salón según lo cobrado por cada garzón; cocina y barra según las horas de su turno.

    Si no hay turnos planificados, la parte de cocina y barra se divide igual entre su personal activo.
    """
    from apps.team.models import Shift
    sales = session.sales.filter(voided_at=None)
    by_waiter = {r['waiter']: r['t'] for r in sales.order_by().values('waiter').annotate(t=Sum('tip')) if r['t']}
    bonuses = defaultdict(int)
    for row in SaleLine.objects.filter(sale__in=sales, bonus__gt=0).values('by').annotate(t=Sum('bonus')):
        bonuses[row['by']] += row['t']
    total = sum(by_waiter.values())
    staff = {s.user_id: s for s in Staff.objects.select_related('user')}
    hours = defaultdict(int)
    for row in Shift.objects.filter(start__lt=session.closed_at, end__gt=session.opened_at):
        person = staff.get(row.user_id)
        if person and person.role in ('COCINA', 'BARRA'):
            start, end = max(row.start, session.opened_at), min(row.end, session.closed_at)
            hours[row.user_id] += max(1, int((end - start).total_seconds()))
    if not hours:
        hours = {pk: 1 for pk, s in staff.items() if s.user.is_active and s.role in ('COCINA', 'BARRA')}
    back = total - round_div(total * Config.get().tip_floor_share, 100) if hours else 0
    waiters = sorted(set(by_waiter) | set(bonuses), key=lambda k: k or 0)
    entries = []
    for pk, amount in zip(waiters, split(total - back, [by_waiter.get(w, 0) for w in waiters])):
        entries.append((pk, 'floor', amount, bonuses.get(pk, 0)))
    for pk, amount in zip(hours, split(back, list(hours.values()))):
        entries.append((pk, 'back', amount, 0))
    TipPayout.objects.bulk_create([
        TipPayout(session=session, user_id=pk, name=staff[pk].name if pk in staff else 'Sin asignar', pool=pool, amount=a, bonus=b)
        for pk, pool, a, b in entries if a or b])


def people(sales, *by):
    """Personas atendidas. Una mesa que paga en varias partes nunca suma más que sus comensales."""
    out = defaultdict(Decimal)
    for r in sales.order_by().values('order', 'order__guests', *by).annotate(g=Sum('guests')):
        out[tuple(r[k] for k in by)] += min(r['g'], r['order__guests'])
    return out


def shift_guests():
    """Personas sentadas en mesas desde que se abrieron las cajas en curso. No cuenta mesas liberadas sin consumo ni ventas de mostrador."""
    total = 0
    for register, start in CashSession.objects.filter(closed_at=None).values_list('register', 'opened_at'):
        orders = Order.objects.filter(register=register, opened_at__gte=start, table__isnull=False)
        paid = Sale.objects.filter(order=OuterRef('pk'), voided_at=None)
        total += orders.filter(Q(status__in=Order.LIVE) | Exists(paid)).aggregate(n=Sum('guests'))['n'] or 0
    return total


def recent_payments(minutes=20):
    """Cobros recientes, para avisar a quien atiende la mesa."""
    rows = Sale.objects.filter(voided_at=None, at__gte=timezone.now() - timedelta(minutes=minutes)).select_related('order__table')[:40]
    return [{'id': s.pk, 'title': s.order.title, 'table': s.order.table_id, 'waiter': s.order.waiter_id, 'by': s.user_id, 'total': s.total, 'at': s.at, 'closed': s.order.status == Order.CLOSED} for s in rows]


def closing(order):
    """Resumen de una mesa recién pagada, para quien la cobró y quien la atendió."""
    paid = [s for s in order.sales.all() if not s.voided_at]
    return {'order': order.pk, 'title': order.title, 'table': order.table_id, 'waiter': order.waiter_id, 'by': max(paid, key=lambda s: s.pk).user_id if paid else None,
            'net': sum(s.net for s in paid), 'tip': sum(s.tip for s in paid), 'total': sum(s.total for s in paid)}


def opinions(order):
    return [review_row(s) for s in order.surveys.select_related('order__table', 'order__waiter')]


def review_row(survey):
    order = survey.order
    return {'id': survey.pk, 'order': order.pk, 'title': order.title, 'table': order.table_id, 'live': order.status in Order.LIVE, 'rating': survey.rating, 'service': survey.service, 'low': survey.low,
            'comment': survey.comment, 'at': survey.at, 'waiter_id': order.waiter_id, 'waiter': (order.waiter.first_name or order.waiter.username) if order.waiter else ''}


def notices(user, lead, minutes=20):
    """Avisos personales: mesas propias que se pagaron, opiniones de sus clientes y, para quien está a cargo, las malas experiencias.

    El garzón ve la opinión solo cuando la mesa ya está pagada, para que el cliente responda con libertad.
    Quien está a cargo ve de inmediato las notas bajas: todavía se puede reparar la visita.
    """
    since = timezone.now() - timedelta(minutes=minutes)
    mine = Order.objects.filter(waiter=user, status=Order.CLOSED)
    closed = [closing(o) for o in mine.filter(closed_at__gte=since, sales__voided_at=None, sales__isnull=False).distinct().select_related('table').prefetch_related('sales')]
    parts = Sale.objects.filter(voided_at=None, at__gte=since, order__waiter=user, order__status__in=Order.LIVE).exclude(user=user).select_related('order__table')
    opinions = Survey.objects.select_related('order__table', 'order__waiter')
    return {
        'closed': closed, 'parts': [{'id': s.pk, 'title': s.order.title, 'total': s.total, 'due': totals(s.order)['due']} for s in parts],
        'reviews': [review_row(s) for s in opinions.filter(order__in=mine).filter(Q(at__gte=since) | Q(order__closed_at__gte=since))],
        'alerts': [review_row(s) for s in opinions.filter(Survey.LOW, resolved=False, at__gte=timezone.now() - timedelta(hours=3)).exclude(order__waiter=user)] if lead else [],
    }


def my_shift(user):
    """Lo que lleva la persona desde que se abrió la caja (o en el día, si ya cerró)."""
    start = CashSession.objects.filter(closed_at=None).order_by('opened_at').values_list('opened_at', flat=True).first() or day_begins(business_day())
    sales = Sale.objects.filter(voided_at=None, at__gte=start, waiter=user)
    agg = sales.aggregate(s=Sum('subtotal'), d=Sum('discount'), t=Sum('tip'), n=Count('order', distinct=True))
    opinions = Survey.objects.filter(order__waiter=user, order__status=Order.CLOSED).select_related('order__table', 'order__waiter')
    month = opinions.filter(at__gte=timezone.now() - timedelta(days=30), service__isnull=False).aggregate(avg=Avg('service'), n=Count('id'))
    return {'since': start, 'visits': agg['n'], 'net': (agg['s'] or 0) - (agg['d'] or 0), 'tip': agg['t'] or 0, 'guests': float(people(sales)[()]) if agg['n'] else 0,
            'month': month, 'reviews': [review_row(s) for s in opinions.filter(Q(at__gte=start) | Q(order__closed_at__gte=start))[:60]]}


RANK = {'part': 2, 'bill': 2, 'open': 1, 'idle': 1}  # arriba lo que requiere cobrar


def visit_state(order, valid, live):
    """Etapa de la cuenta: sin pedir, abierta, con precuenta (`bill`), con un pago parcial (`part`), pagada o anulada."""
    if order.status not in Order.LIVE:
        return 'paid' if valid else 'void'
    if valid:
        return 'part'
    if live and live['empty']:
        return 'idle'
    return 'bill' if order.status == Order.BILL else 'open'


def visits(sales, live=()):
    """Agrupa los cobros por visita: una fila por mesa o pedido, con el detalle de cada cliente.

    `live` son las cuentas abiertas (`open_sales`): lo que falta por cobrar se suma a la visita a la que pertenece.
    """
    groups, pending = {}, {x['order'].pk: x for x in live}
    for sale in sales:
        groups.setdefault(sale.order_id, (sale.order, []))[1].append(sale)
    for pk, x in pending.items():
        groups.setdefault(pk, (x['order'], []))
    names, out = dict(Payment.METHODS), []
    for pk, (order, rows) in groups.items():
        rows, valid = sorted(rows, key=lambda s: s.pk), [s for s in rows if not s.voided_at]
        accounts, members = {a['n']: a['name'] for a in order.accounts}, {m.seat: m.customer.name for m in order.members.all()}
        clients = {}

        def add(seat, name, qty, amount, tip=0, due=0, off=0):
            seat = seat if seat in accounts else 0
            c = clients.setdefault(seat, {'seat': seat, 'name': accounts.get(seat, 'Sin asignar'), 'customer': members.get(seat, ''), 'net': 0, 'tip': 0, 'due': 0, 'discount': 0, 'lines': {}})
            c['net'] += amount - off
            c['discount'] += off
            c['tip'] += tip
            c['due'] += due
            line = c['lines'].setdefault(name, {'name': name, 'qty': 0, 'amount': 0})
            line['qty'] += qty
            line['amount'] += amount

        for sale in valid:
            lines = list(sale.lines.all())
            shares = split(sale.net, [l.amount for l in lines])  # descuento y propina, en proporción a lo consumido
            for line, net, tip in zip(lines, shares, split(sale.tip, [l.amount for l in lines])):
                add(line.line.seat if line.line else 0, line.name, line.qty, line.amount, tip, off=line.amount - net)
        x = pending.get(pk)
        for row in x['rows'] if x else []:
            line = row['line']
            add(line.seat, line.name, line.qty - line.paid_qty, row['due'], due=row['due'])
        due, net, tip = x['due'] if x else 0, sum(s.net for s in valid), sum(s.tip for s in valid)
        methods = {p.method: names[p.method] for s in (valid or rows) for p in s.payments.all()}
        table, waiter = order.table, order.waiter
        out.append({
            'id': pk, 'state': visit_state(order, valid, x), 'bill_at': order.bill_at, 'label': rows[-1].label if rows else order.title,
            'name': order.label if order.table_id else '', 'channel': order.get_channel_display(), 'room': table.room.name if table else '', 'guests': order.guests,
            'waiter': (waiter.first_name or waiter.username) if waiter else '', 'waiter_id': order.waiter_id, 'register': rows[-1].session.register.name if rows else order.register.name if order.register else '',
            'opened_at': order.opened_at, 'at': rows[-1].at if rows else order.opened_at, 'net': net + due, 'tip': tip, 'total': net + due + tip, 'due': due, 'discount': sum(s.discount for s in valid),
            'voids': len(rows) - len(valid), 'refunded': sum(r.amount + r.tip for s in rows for r in s.refunds.all()), 'sales': [s.pk for s in rows], 'methods': [{'id': k, 'method': v} for k, v in methods.items()],
            'clients': [{**c, 'total': c['net'] + c['tip'], 'lines': list(c['lines'].values())} for c in sorted(clients.values(), key=lambda c: (c['seat'] == 0, c['seat']))],
        })
    out.sort(key=lambda v: (RANK.get(v['state'], 0), v['at']), reverse=True)
    return out


def paid_between(start, end):
    """Ventas cobradas en un período, sin propina y con descuentos."""
    paid = Sale.objects.filter(voided_at=None, at__gte=start, at__lt=end)
    agg = paid.aggregate(s=Sum('subtotal'), d=Sum('discount'), n=Count('id'))
    return {'net': (agg['s'] or 0) - (agg['d'] or 0), 'guests': float(people(paid)[()]), 'count': agg['n']}
