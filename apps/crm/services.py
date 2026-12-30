"""Puntos: de quién es cada cuenta, cuánto gana y cuánto puede usar."""
from collections import defaultdict

from django.db.models import F
from django.db.models.functions import Greatest

from apps.core.models import Config

from .models import Customer, PointEntry


def member_of(order, seat):
    return next((m for m in order.members.all() if m.seat == seat), None)


def payer(order, seats):
    """Cliente de un cobro: el de la cuenta si se paga una sola; si no, el de la mesa. Devuelve (cliente, dueño de la marca de canje)."""
    member = member_of(order, next(iter(seats))) if len(seats) == 1 else None
    return (member.customer, member) if member else (order.customer, order)


def points_for(net):
    return int(net * Config.get().points_rate / 100)


def pending(order, seat=None):
    """[(cobro, puntos)] ya pagados que todavía no se entregan a nadie. `seat=None` es lo que no pertenece a una cuenta con cliente propio."""
    out = []
    for sale in order.sales.filter(voided_at=None).prefetch_related('lines__line', 'entries'):
        earned = [e for e in sale.entries.all() if e.points > 0]
        if any(e.seat is None for e in earned) or (sale.customer_id and sale.points_earned and not earned):
            continue
        nets, taken = defaultdict(int), {e.seat for e in earned}
        for row in sale.lines.all():
            nets[row.line.seat if row.line else 0] += row.net_amount
        net = sum(v for k, v in nets.items() if k not in taken) if seat is None else 0 if seat in taken else nets[seat]
        if points_for(net):
            out.append((sale, points_for(net)))
    return out


def change(customer, points, note, sale=None, seat=None):
    row = Customer.objects.get(pk=customer.pk)
    row.points = customer.points = max(0, row.points + points)
    row.save(update_fields=['points'])
    PointEntry.objects.create(customer=row, points=points, note=note, sale=sale, seat=seat)


def credit(order, customer, seat=None):
    """Entrega los puntos pendientes una sola vez, se pague antes o después de identificarse."""
    for sale, points in pending(order, seat):
        change(customer, points, f'Venta {sale.pk}', sale, seat)
        sale.points_earned += points
        if not sale.customer_id and {l.line.seat if l.line else 0 for l in sale.lines.all()} == {seat} or seat is None:
            sale.customer = sale.customer or customer
        sale.save(update_fields=['points_earned', 'customer'])


def refund(sale, seat, net, used):
    """Al devolver un producto: el cliente recupera los puntos que usó en él y deja de ganar los que le dio."""
    spent = sale.entries.filter(points__lt=0).first()
    if spent and used:  # se rebaja el canje original: no es una ganancia nueva
        Customer.objects.filter(pk=spent.customer_id).update(points=F('points') + used)
        PointEntry.objects.filter(pk=spent.pk).update(points=spent.points + used)
        sale.points_used -= used
    earned = {e.seat: e for e in sale.entries.filter(points__gt=0)}
    entry = earned.get(seat) or earned.get(None)
    lost = min(points_for(net), entry.points) if entry else 0
    if lost:
        Customer.objects.filter(pk=entry.customer_id).update(points=Greatest(0, F('points') - lost))
        PointEntry.objects.filter(pk=entry.pk).update(points=entry.points - lost)
        sale.points_earned = max(0, sale.points_earned - lost)


def revert(sale):
    """Al anular un cobro, cada cliente vuelve al saldo que tenía."""
    totals = defaultdict(int)
    for entry in sale.entries.all():
        totals[entry.customer_id] += entry.points
    if not totals and sale.customer_id and sale.points_earned != sale.points_used:  # cobros anteriores a las cuentas con cliente propio
        totals[sale.customer_id] = sale.points_earned - sale.points_used
    for customer in Customer.objects.filter(pk__in=totals):
        if totals[customer.pk]:
            change(customer, -totals[customer.pk], f'Anulación venta {sale.pk}')
