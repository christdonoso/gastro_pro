import csv
import io
import re
from collections import defaultdict
from datetime import timedelta

from django.db.models import F, Sum
from django.utils import timezone

from apps.core.http import api, period, to_date
from apps.core.models import Staff
from apps.purchasing.models import Bill
from apps.sales.models import Payment, Sale, SaleLine
from apps.salon.models import CHANNELS
from apps.stock.models import Movement
from apps.team.models import Shift

from .models import Deposit

GROUP = {'debit': 'card', 'credit': 'card', 'transfer': 'transfer', 'cash': 'cash'}
VAT = 1.19


def value_of(kind, start, end):
    total = Movement.objects.filter(kind=kind, at__gte=start, at__lt=end).aggregate(t=Sum(F('quantity') * F('unit_cost')))['t']
    return float(-(total or 0))


@api('finance')
def pnl(request, data):
    """Resultado del período con valores netos (sin IVA)."""
    start, end, first, last = period(data, 'month')
    now = timezone.now()
    sales = Sale.objects.filter(voided_at=None, at__gte=start, at__lt=end)
    agg = sales.aggregate(s=Sum('subtotal'), d=Sum('discount'))
    gross = (agg['s'] or 0) - (agg['d'] or 0)
    income = gross / VAT
    food, waste = value_of('sale', start, end), value_of('waste', start, end)
    rates = dict(Staff.objects.values_list('user_id', 'hourly_cost'))
    # Turnos planificados ya trabajados × costo por hora
    labor = sum(max(0, (min(s.end, now, end) - max(s.start, start)).total_seconds()) / 3600 * rates.get(s.user_id, 0)
                for s in Shift.objects.filter(start__lt=min(now, end), end__gt=start))
    payments = Payment.objects.filter(sale__in=sales)
    fees = float(payments.aggregate(t=Sum('fee'))['t'] or 0)
    skip = ('food', 'payroll', 'taxes')
    bills = Bill.objects.filter(date__gte=first, date__lte=last, void_at=None).prefetch_related('lines')
    if not labor:  # sin turnos valorizados, se usan las remuneraciones registradas
        labor = sum(b.total for b in bills if b.kind == 'payroll')
    names, expenses = dict(Bill.KINDS), defaultdict(float)
    centers = defaultdict(lambda: {'sales': 0.0, 'food': 0.0, 'fees': 0.0, 'expenses': 0.0})
    for b in bills:
        detail = [(l.kind, l.net) for l in b.lines.all() if not l.ingredient_id] if b.lines.all() else [(b.kind, b.total / VAT if b.net is None else b.net)]
        for kind, net in detail:
            if kind in skip:
                continue
            expenses[names[kind]] += net
            if b.center:
                centers[b.center]['expenses'] += net
    categories = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in SaleLine.objects.filter(sale__in=sales).values('category', 'sale__channel').annotate(a=Sum('net_amount'), c=Sum('cost'), q=Sum('qty')):
        cell = categories[r['category']]
        cell[0] += r['a'] / VAT
        cell[1] += float(r['c'])
        cell[2] += float(r['q'])
        centers[r['sale__channel']]['sales'] += r['a'] / VAT
        centers[r['sale__channel']]['food'] += float(r['c'])
    for r in payments.values('sale__channel').annotate(f=Sum('fee')):
        centers[r['sale__channel']]['fees'] += r['f']
    daily = defaultdict(float)
    for day, s, d in sales.values_list('session__day', 'subtotal', 'discount'):
        daily[day] += (s - d) / VAT
    days = [first + timedelta(days=n) for n in range(min((last - first).days + 1, 92))]
    fixed = sum(expenses.values())
    channel_names = dict(CHANNELS)
    ratio = lambda v: round(v / income * 100, 1) if income else 0
    prime = food + waste + labor
    return {
        'gross': gross, 'income': round(income), 'vat': round(gross - income), 'food': round(food), 'waste': round(waste), 'labor': round(labor), 'fees': round(fees),
        'expenses': [{'name': k, 'value': round(v)} for k, v in sorted(expenses.items(), key=lambda x: -x[1])], 'expenses_total': round(fixed),
        'prime': round(prime), 'prime_pct': ratio(prime), 'food_pct': ratio(food + waste), 'labor_pct': ratio(labor),
        'result': round(income - prime - fees - fixed), 'result_pct': ratio(income - prime - fees - fixed),
        'categories': sorted(({'name': k, 'sales': round(s), 'cost': round(c), 'qty': round(q, 1), 'margin': round(s - c), 'pct': round((s - c) / s * 100, 1) if s else 0} for k, (s, c, q) in categories.items()), key=lambda r: -r['margin']),
        'centers': [{'name': channel_names.get(k, k), **{f: round(v) for f, v in c.items()}, 'margin': round(c['sales'] - c['food'] - c['fees'] - c['expenses'])} for k, c in centers.items()],
        'daily': [{'date': d, 'value': round(daily[d])} for d in days],
        'no_wages': not labor,
    }


@api('finance')
def reconcile(request, data):
    """Ventas del POS menos comisión esperada contra lo abonado en banco."""
    start, end, first, last = period(data, 'week', calendar=True)  # el banco separa los días a medianoche
    cells = defaultdict(lambda: [0, 0, 0])
    for p in Payment.objects.filter(sale__voided_at=None, sale__at__gte=start, sale__at__lt=end).exclude(method='cash').select_related('sale'):
        cell = cells[(timezone.localtime(p.sale.at).date(), GROUP[p.method])]
        cell[0] += p.amount
        cell[1] += p.fee
    for d in Deposit.objects.filter(sales_date__gte=first, sales_date__lte=last).exclude(method='cash'):
        cells[(d.sales_date, d.method)][2] += d.amount
    names, rows = dict(Deposit.METHODS), []
    for (day, method), (sold, fee, paid) in sorted(cells.items(), key=lambda x: (x[0][0], x[0][1]), reverse=True):
        gap = paid - (sold - fee)
        limit = max(50, (sold - fee) * 0.005)
        rows.append({'date': day, 'method': names[method], 'sold': sold, 'fee': fee, 'expected': sold - fee, 'paid': paid, 'gap': gap,
                     'status': 'pending' if not paid else 'ok' if abs(gap) <= limit else 'diff'})
    return {'rows': rows, 'deposits': [{'id': d.pk, 'date': d.date, 'sales_date': d.sales_date, 'method': names[d.method], 'amount': d.amount, 'reference': d.reference}
                                       for d in Deposit.objects.filter(sales_date__gte=first, sales_date__lte=last)]}


@api('finance', bump=('finance',), methods=('POST',))
def import_deposits(request, data):
    """Pega o sube la cartola: fecha_abono;fecha_venta;medio;monto;referencia."""
    text = str(data.get('text') or '')
    if len(text) > 500_000:
        raise ValueError('El archivo es demasiado grande.')
    words = {'tarjeta': 'card', 'transbank': 'card', 'getnet': 'card', 'transferencia': 'transfer', 'efectivo': 'cash'}
    made = skipped = 0
    first_line = text.strip().split('\n')[0]
    sep = next((s for s in (';', '\t', ',') if s in first_line), ';')
    for number, row in enumerate(csv.reader(io.StringIO(text.strip()), delimiter=sep), 1):
        if len(row) < 4 or not re.search(r'\d', row[0]):
            continue
        dates = []
        for cell in row[:2]:
            parts = re.match(r'(\d{2})[-/](\d{2})[-/](\d{4})$', cell.strip())
            dates.append(to_date('-'.join(reversed(parts.groups())) if parts else cell.strip(), f'Fila {number}', True))
        method = next((v for k, v in words.items() if k in row[2].lower()), None)
        amount = re.sub(r'\D', '', row[3])
        if not method or not amount:
            raise ValueError(f'Fila {number}: revisa el medio o el monto.')
        reference = row[4].strip()[:60] if len(row) > 4 else ''
        same = dict(date=dates[0], sales_date=dates[1], method=method, amount=int(amount), reference=reference)
        if Deposit.objects.filter(**same).exists():
            skipped += 1
        else:
            Deposit.objects.create(**same)
            made += 1
    if not made and not skipped:
        raise ValueError('No se encontraron abonos. Usa el formato: fecha abono; fecha venta; medio; monto; referencia.')
    return {'made': made, 'skipped': skipped}


@api('finance')
def cashflow(request, data):
    """Próximos 30 días: ingresos proyectados por día de semana contra vencimientos."""
    today = timezone.localdate()
    since = timezone.now() - timedelta(days=28)
    sums, seen, oldest = defaultdict(int), defaultdict(set), None
    for day, total, tip in Sale.objects.filter(voided_at=None, at__gte=since).values_list('session__day', 'total', 'tip'):
        if day < today:
            sums[day.weekday()] += total - tip
            seen[day.weekday()].add(day)
            oldest = min(oldest or day, day)
    weeks = max(1, -(-((today - oldest).days) // 7)) if oldest else 1
    average = {d: sums[d] / weeks for d in sums}
    unpaid = list(Bill.objects.filter(paid_at=None, void_at=None, due__lte=today + timedelta(days=30)).select_related('supplier'))
    by_day = defaultdict(list)
    for b in unpaid:
        by_day[max(b.due, today)].append({'id': b.pk, 'name': b.description or (b.supplier.name if b.supplier else b.get_kind_display()), 'total': b.total, 'late': b.due < today})
    balance, rows = 0, []
    for n in range(31):
        day = today + timedelta(days=n)
        income, out = round(average.get(day.weekday(), 0)), sum(b['total'] for b in by_day[day])
        balance += income - out
        rows.append({'date': day, 'income': income, 'out': out, 'balance': balance, 'bills': by_day[day]})
    return {'rows': rows, 'late': sum(b.total for b in unpaid if b.due < today), 'due': sum(b.total for b in unpaid), 'income': sum(r['income'] for r in rows)}
