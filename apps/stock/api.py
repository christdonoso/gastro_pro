from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.http import api, need, period, to_date, to_dec, to_int, to_text
from apps.core.models import audit

from .models import Count, CountLine, Ingredient, Lot, Movement, Production, Warehouse
from .services import Kitchen, move, produce, refresh_availability


@api('stock', 'stock_ops', 'menu', 'purchasing')
def items(request, data):
    kitchen, today = Kitchen(), timezone.localdate()
    use = {r['ingredient']: -r['q'] for r in Movement.objects.filter(kind__in=('sale', 'produce', 'waste'), quantity__lt=0, at__gte=timezone.now() - timedelta(days=14))
           .order_by().values('ingredient').annotate(q=Sum('quantity'))}
    lots = defaultdict(list)
    for lot in Lot.objects.filter(quantity__gt=0, expires__isnull=False).order_by('expires'):
        lots[lot.ingredient_id].append({'qty': lot.quantity, 'expires': lot.expires, 'late': lot.expires < today})
    rows = []
    for i in Ingredient.objects.select_related('warehouse', 'supplier'):
        cost, daily = kitchen.unit_cost(i.pk), use.get(i.pk, 0) / 14
        rows.append({
            'id': i.pk, 'name': i.name, 'sku': i.sku, 'category': i.category, 'category_name': i.get_category_display(), 'taxes': i.taxes, 'unit': i.unit, 'warehouse': i.warehouse_id, 'warehouse_name': i.warehouse.name, 'stock': i.stock,
            'min_stock': i.min_stock, 'cost': round(float(cost), 4), 'pack_name': i.pack_name, 'pack_qty': i.pack_qty, 'supplier': i.supplier_id,
            'is_prep': i.is_prep, 'yield_qty': i.yield_qty, 'shelf_days': i.shelf_days, 'active': i.active, 'value': round(max(i.stock, 0) * cost),
            'days_left': round(float(i.stock / daily), 1) if daily > 0 else None, 'lots': lots[i.pk], 'low': i.min_stock > 0 and i.stock <= i.min_stock,
        })
    return {'rows': rows, 'warehouses': list(Warehouse.objects.values('id', 'name')), 'categories': Ingredient.CATEGORIES}


@api('stock', 'stock_ops')
def movements(request, data):
    start, end, *_ = period(data, 'week')
    rows = Movement.objects.filter(at__gte=start, at__lt=end).select_related('ingredient', 'user')
    if data.get('ingredient'):
        rows = rows.filter(ingredient=to_int(data['ingredient'], 'Insumo'))
    if data.get('kind'):
        rows = rows.filter(kind=data['kind'])
    return {'kinds': Movement.KINDS, 'rows': [{'at': m.at, 'ingredient': m.ingredient_id, 'name': m.ingredient.name, 'unit': m.ingredient.unit, 'kind': m.get_kind_display(), 'quantity': m.quantity,
                      'value': round(m.quantity * m.unit_cost), 'note': m.note, 'user': m.user.first_name or m.user.username if m.user else ''} for m in rows[:5000]]}


@api('stock', bump=('stock',), methods=('POST',))
def initial(request, data):
    """Carga de stock inicial o ingreso sin orden de compra."""
    item = Ingredient.objects.get(pk=data.get('ingredient'))
    move(item, Movement.INITIAL, to_dec(data.get('quantity'), 'Cantidad', True), request.user, expires=to_date(data.get('expires')), note=to_text(data.get('note'), 'Nota') or 'Ingreso manual')
    refresh_availability()


@api('stock', 'stock_ops', 'floor', bump=('stock',))
def waste(request, data):
    if request.method == 'GET':
        need(request.user, 'stock', 'stock_ops')
        start, end, *_ = period(data, '30d')
        rows = list(Movement.objects.filter(kind='waste', at__gte=start, at__lt=end).select_related('ingredient', 'responsible', 'user'))
        reasons, people = defaultdict(float), defaultdict(float)
        for m in rows:
            value = float(-m.quantity * m.unit_cost)
            reasons[m.get_reason_display()] += value
            who = m.responsible or m.user
            people[(who.get_full_name() or who.username) if who else 'Sin responsable'] += value
        rank = lambda d: [{'name': k, 'value': round(v)} for k, v in sorted(d.items(), key=lambda x: -x[1])]
        return {'total': round(sum(reasons.values())), 'reasons': rank(reasons), 'people': rank(people), 'rows': [{
            'at': m.at, 'name': m.ingredient.name, 'unit': m.ingredient.unit, 'quantity': -m.quantity, 'value': round(-m.quantity * m.unit_cost), 'note': m.note,
            'reason': m.get_reason_display(), 'responsible': (m.responsible or m.user).get_full_name() if (m.responsible or m.user) else ''} for m in rows[:200]]}
    if data.get('reason') not in dict(Movement.REASONS):
        raise ValueError('Selecciona el motivo de la merma.')
    who = get_user_model().objects.get(pk=data['responsible']) if data.get('responsible') else request.user
    qty = to_dec(data.get('quantity'), 'Cantidad', True)
    kitchen, note = Kitchen(), to_text(data.get('note'), 'Nota', 160)
    if data.get('product'):
        needs = kitchen.needs(to_int(data['product'], 'Plato'), qty, [], kitchen.stock())
        if not needs:
            raise ValueError('Ese plato no tiene receta: registra la merma por insumo.')
    else:
        needs = {to_int(data.get('ingredient'), 'Insumo'): qty}
    for pk, amount in needs.items():
        if pk not in kitchen.items:
            raise ValueError('Selecciona un insumo.')
        move(kitchen.items[pk], Movement.WASTE, -amount, request.user, cost=kitchen.unit_cost(pk), reason=data['reason'], note=note, responsible=who)
    refresh_availability()


@api('stock', 'stock_ops', bump=('stock',))
def counts(request, data):
    if request.method == 'GET':
        kitchen = Kitchen()
        return {'rows': [{'id': c.pk, 'warehouse': c.warehouse.name if c.warehouse else '', 'created': c.created, 'closed': c.closed,
                          'lines': c.lines.count(), 'counted': c.lines.filter(counted__isnull=False).count(),
                          'diff': round(sum((l.counted - l.expected) * kitchen.unit_cost(l.ingredient_id) for l in c.lines.all() if l.expected is not None)) if c.closed else None}
                         for c in Count.objects.select_related('warehouse')[:30]]}
    warehouse = Warehouse.objects.get(pk=data.get('warehouse'))
    if Count.objects.filter(warehouse=warehouse, closed=None).exists():
        raise ValueError('Ya hay un conteo abierto en esa bodega.')
    chosen = Ingredient.objects.filter(warehouse=warehouse, active=True)
    if data.get('cyclic'):  # conteo cíclico: los de mayor valor en consumo primero
        used = {r['ingredient']: -(r['v'] or 0) for r in Movement.objects.filter(kind='sale', at__gte=timezone.now() - timedelta(days=30)).order_by()
                .values('ingredient').annotate(v=Sum(F('quantity') * F('unit_cost')))}
        chosen = sorted(chosen, key=lambda i: -used.get(i.pk, 0))[:12]
    count = Count.objects.create(warehouse=warehouse, user=request.user)
    CountLine.objects.bulk_create([CountLine(count=count, ingredient=i) for i in chosen])
    return {'id': count.pk}


@api('stock', 'stock_ops', bump=('stock',))
def count(request, data, pk):
    row, kitchen = Count.objects.select_related('warehouse').get(pk=pk), Kitchen()
    if request.method == 'POST':
        if row.closed:
            raise ValueError('El conteo ya está cerrado.')
        for entry in data.get('lines') or []:
            value = None if entry.get('counted') in (None, '') else to_dec(entry['counted'], 'Conteo')
            row.lines.filter(pk=entry['id']).update(counted=value)
        if data.get('close'):
            need(request.user, 'stock')
            for line in row.lines.filter(counted__isnull=False).select_related('ingredient'):
                line.expected = line.ingredient.stock
                line.save(update_fields=['expected'])
                move(line.ingredient, Movement.COUNT, line.counted - line.expected, request.user, cost=kitchen.unit_cost(line.ingredient_id), note=f'Conteo #{row.pk}')
            row.lines.filter(counted__isnull=True).delete()
            row.closed = timezone.now()
            row.save(update_fields=['closed'])
            audit(request.user, 'Conteo cerrado', f'#{row.pk} {row.warehouse}')
            refresh_availability()
    return {'id': row.pk, 'warehouse': row.warehouse.name if row.warehouse else '', 'closed': row.closed, 'lines': [{
        'id': l.pk, 'name': l.ingredient.name, 'unit': l.ingredient.unit, 'counted': l.counted, 'expected': l.expected if row.closed else None,
        'value': round((l.counted - l.expected) * kitchen.unit_cost(l.ingredient_id)) if row.closed else None} for l in row.lines.select_related('ingredient')]}


@api('stock', 'stock_ops', bump=('stock',))
def productions(request, data):
    if request.method == 'POST':
        prep = Ingredient.objects.get(pk=data.get('prep'), is_prep=True)
        Production.objects.create(prep=prep, quantity=to_dec(data.get('quantity'), 'Cantidad', True), due=to_date(data.get('due'), 'Para el día', True), user=request.user)
        return None
    today = timezone.localdate()
    use = defaultdict(Decimal)
    for r in Movement.objects.filter(kind='sale', ingredient__is_prep=True, at__gte=timezone.now() - timedelta(days=28)).select_related('ingredient'):
        if timezone.localtime(r.at).weekday() == today.weekday():
            use[r.ingredient_id] -= r.quantity
    planned = {r['prep']: r['q'] for r in Production.objects.filter(done_at=None).order_by().values('prep').annotate(q=Sum('quantity'))}
    suggest = []
    for i in Ingredient.objects.filter(is_prep=True, active=True):
        target = max(i.min_stock, use[i.pk] / 4 * Decimal('1.15'))
        gap = target - i.stock - planned.get(i.pk, 0)
        if gap > 0:
            suggest.append({'id': i.pk, 'name': i.name, 'unit': i.unit, 'stock': i.stock, 'quantity': round(gap)})
    rows = list(Production.objects.filter(done_at=None).select_related('prep')) + list(Production.objects.exclude(done_at=None).select_related('prep').order_by('-done_at')[:20])
    return {'suggest': suggest, 'rows': [{'id': p.pk, 'name': p.prep.name, 'unit': p.prep.unit, 'quantity': p.quantity, 'due': p.due, 'done_at': p.done_at, 'expires': p.expires} for p in rows],
            'preps': list(Ingredient.objects.filter(is_prep=True, active=True).values('id', 'name', 'unit', 'yield_qty'))}


@api('stock', 'stock_ops', bump=('stock',), methods=('POST',))
def production_done(request, data, pk):
    production = Production.objects.select_related('prep').get(pk=pk)
    if data.get('delete'):
        if production.done_at:
            raise ValueError('La producción ya se realizó.')
        production.delete()
        return
    if production.done_at:
        raise ValueError('La producción ya se registró.')
    produce(production, to_dec(data.get('quantity') or production.quantity, 'Cantidad', True), request.user)


@api('stock', 'finance')
def compare(request, data):
    """Consumo esperado por receta contra lo realmente registrado (consumo + ajustes de conteo) en un período."""
    from apps.salon.models import Line
    from .services import modifiers_for
    start, end, *_ = period(data, 'week')
    kitchen, expected = Kitchen(), defaultdict(Decimal)
    lines = list(Line.objects.filter(ready_at__gte=start, ready_at__lt=end).exclude(status=Line.VOID))
    mods, endless = modifiers_for(lines), defaultdict(Decimal)
    for line in lines:
        for pk, qty in kitchen.needs(line.product_id, line.qty, mods(line), endless).items():
            expected[pk] += qty
    sums = defaultdict(lambda: defaultdict(Decimal))
    for r in Movement.objects.filter(at__gte=start, at__lt=end).order_by().values('ingredient', 'kind').annotate(q=Sum('quantity')):
        sums[r['ingredient']][r['kind']] += r['q']
    rows = []
    for pk in {*expected, *sums}:
        item, s = kitchen.items[pk], sums[pk]
        real = -(s['sale'] + s['count'])
        if not (expected[pk] or real or s['waste']):
            continue
        gap = real - expected[pk]
        rows.append({'id': pk, 'name': item.name, 'unit': item.unit, 'expected': expected[pk], 'recorded': -s['sale'], 'count': s['count'], 'waste': -s['waste'], 'bought': s['buy'],
                     'gap': gap, 'pct': round(float(gap / expected[pk] * 100), 1) if expected[pk] else None, 'value': round(gap * kitchen.unit_cost(pk))})
    return {'rows': sorted(rows, key=lambda r: -abs(r['value']))}


@api('stock', 'finance')
def insights(request, data):
    """Faltantes y sobrantes que se repiten entre conteos cerrados."""
    kitchen, cells = Kitchen(), defaultdict(lambda: [0, 0, 0, Decimal(0), Decimal(0)])
    closed = list(Count.objects.exclude(closed=None).values_list('pk', flat=True)[:30])
    for l in CountLine.objects.filter(count__in=closed, expected__isnull=False, counted__isnull=False).select_related('ingredient'):
        gap, cell = l.counted - l.expected, cells[l.ingredient_id]
        cell[0] += 1
        cell[1] += gap < 0
        cell[2] += gap > 0
        cell[3] += gap
        cell[4] += gap * kitchen.unit_cost(l.ingredient_id)
    rows = [{'id': pk, 'name': kitchen.items[pk].name, 'unit': kitchen.items[pk].unit, 'counts': c[0], 'short': c[1], 'over': c[2], 'gap': c[3], 'value': round(c[4])} for pk, c in cells.items() if c[1] or c[2]]
    return {'counts': len(closed), 'rows': sorted(rows, key=lambda r: r['value'])}
