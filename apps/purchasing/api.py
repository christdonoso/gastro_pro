import math
import secrets
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone

from apps.core.http import api, need, to_date, to_dec, to_int, to_text
from apps.core.models import Pulse, audit
from apps.stock.models import Ingredient, Movement
from apps.stock.services import move, refresh_availability, restock

from .models import PAY_METHODS, Bill, BillLine, PricePoint, PurchaseLine, PurchaseOrder, Supplier
from .taxes import RATES, TAXES, clean

VAT = Decimal('1.19')
OPEN = ('draft', 'approved', 'sent')


def demand():
    """Consumo esperado por insumo y día de semana: promedio de 4 semanas con más peso a las recientes."""
    today = timezone.localdate()
    weights = {0: Decimal('0.4'), 1: Decimal('0.3'), 2: Decimal('0.2'), 3: Decimal('0.1')}
    first, usage = today, defaultdict(lambda: defaultdict(Decimal))
    rows = Movement.objects.filter(kind__in=('sale', 'produce'), quantity__lt=0, at__gte=timezone.now() - timedelta(days=28)).values_list('ingredient', 'at', 'quantity')
    for pk, at, quantity in rows:
        day = timezone.localtime(at).date()
        age = (today - day).days
        if 0 < age <= 28:
            first = min(first, day)
            usage[pk][(day.weekday(), (age - 1) // 7)] -= quantity
    weeks = max(1, min(4, math.ceil((today - first).days / 7)))
    scale = sum(weights[w] for w in range(weeks))
    out = {}
    for pk, cells in usage.items():
        out[pk] = [sum(cells.get((d, w), 0) * weights[w] for w in range(weeks)) / scale for d in range(7)]
    return out


@api('purchasing')
def suggestions(request, data):
    """Qué comprar hoy: demanda hasta la próxima entrega + stock mínimo − existencias − pedidos en camino."""
    expected, today = demand(), timezone.localdate()
    coming = defaultdict(Decimal)
    for line in PurchaseLine.objects.filter(order__status__in=OPEN):
        coming[line.ingredient_id] += line.packs * line.pack_qty
    last = {}
    for p in PricePoint.objects.order_by('at', 'id'):
        last[p.ingredient_id] = p
    groups = {}
    for i in Ingredient.objects.filter(active=True, is_prep=False).select_related('supplier'):
        days = 7 + (i.supplier.lead_days if i.supplier else 2)
        need_qty = sum((expected.get(i.pk, [0] * 7)[(today + timedelta(days=n)).weekday()] for n in range(days)), Decimal(0))
        gap = need_qty + i.min_stock - i.stock - coming[i.pk]
        if gap <= 0 or not (i.min_stock or need_qty):
            continue
        packs = math.ceil(gap / (i.pack_qty or 1))
        price = round((last[i.pk].unit_price if i.pk in last else i.cost) * i.pack_qty)
        group = groups.setdefault(i.supplier_id or 0, {'supplier': i.supplier_id, 'name': i.supplier.name if i.supplier else 'Sin proveedor asignado', 'lines': []})
        group['lines'].append({'ingredient': i.pk, 'name': i.name, 'packs': packs, 'pack_name': i.pack_name, 'price': price, 'stock': i.stock, 'unit': i.unit,
                               'expected': round(need_qty), 'days': days, 'urgent': i.stock <= i.min_stock})
    return {'rows': sorted(groups.values(), key=lambda g: g['supplier'] is None)}


def order_dict(o):
    lines = [{'id': l.pk, 'ingredient': l.ingredient_id, 'name': l.ingredient.name, 'packs': l.packs, 'pack_name': l.pack_name, 'pack_qty': l.pack_qty, 'unit': l.ingredient.unit, 'price': l.price, 'taxes': l.ingredient.taxes,
              'received': l.received, 'expires': l.expires} for l in o.lines.all()]
    net = sum((l.received if l.received is not None else l.packs) * l.price for l in o.lines.all())
    billed = [b for b in o.bills.all() if not b.void_at]
    who = lambda u: (u.get_full_name() or u.username) if u else ''
    total = round(net * VAT)
    return {'id': o.pk, 'supplier': o.supplier_id, 'supplier_name': o.supplier.name, 'phone': o.supplier.phone, 'status': o.status, 'status_name': o.get_status_display(), 'created': o.created,
            'expected': o.expected, 'received_at': o.received_at, 'lines': lines, 'total': total, 'notes': o.notes, 'review_note': o.review_note,
            'user': o.user_id, 'user_name': who(o.user), 'receiver': o.receiver_id, 'receiver_name': who(o.receiver), 'reviewer': o.reviewer_id, 'reviewer_name': who(o.reviewer),
            'approved_by': who(o.approved_by), 'approved_at': o.approved_at, 'sent_at': o.sent_at, 'reviewed_at': o.reviewed_at,
            'invoice': {'number': billed[0].number, 'total': billed[0].total, 'diff': billed[0].total - total} if billed else None}


@api('purchasing', bump=('stock',))
def orders(request, data):
    if request.method == 'POST':
        supplier = Supplier.objects.get(pk=data.get('supplier'))
        order = PurchaseOrder.objects.get(pk=data['id']) if data.get('id') else PurchaseOrder(supplier=supplier, user=request.user)
        if order.status not in OPEN:
            raise ValueError('La orden ya no se puede editar.')
        rows = data.get('lines') or []
        if not rows:
            raise ValueError('Agrega al menos un insumo.')
        order.supplier = supplier
        order.expected = to_date(data.get('expected')) or timezone.localdate() + timedelta(days=supplier.lead_days)
        order.notes = to_text(data.get('notes'), 'Notas', 400)
        for role in ('receiver', 'reviewer'):
            setattr(order, f'{role}_id', to_int(data[role], 'Responsable') if data.get(role) else None)
        order.save()
        order.lines.all().delete()
        for row in rows:
            i = Ingredient.objects.get(pk=row.get('ingredient'))
            PurchaseLine.objects.create(order=order, ingredient=i, packs=to_dec(row.get('packs'), i.name, True), pack_name=i.pack_name, pack_qty=i.pack_qty, price=to_int(row.get('price') or 0, i.name, 0, 10**8))
        return {'id': order.pk}
    return {'rows': [order_dict(o) for o in PurchaseOrder.objects.select_related('supplier', 'user', 'receiver', 'reviewer', 'approved_by').prefetch_related('lines__ingredient', 'bills')[:150]]}


@api('purchasing', bump=('stock', 'finance'), methods=('POST',))
def order_action(request, data, pk, action):
    order = PurchaseOrder.objects.select_related('supplier').get(pk=pk)
    now = timezone.now()
    if action == 'approved' and order.status == 'draft':
        order.status, order.approved_by, order.approved_at = 'approved', request.user, now
    elif action == 'sent' and order.status in ('draft', 'approved'):
        if order.status == 'draft':  # solicitar directamente también deja constancia de quién aprobó
            order.approved_by, order.approved_at = request.user, now
        order.status, order.sent_at = 'sent', now
    elif action == 'reviewed' and order.status == 'received':
        order.status, order.reviewer, order.reviewed_at = 'reviewed', request.user, now
        order.review_note = to_text(data.get('note'), 'Observación', 240)
    elif action == 'cancelled' and order.status in OPEN:
        order.status = 'cancelled'
    elif action == 'receive' and order.status in OPEN:
        rows = {int(r['id']): r for r in data.get('lines') or []}
        alerts = []
        for line in order.lines.select_related('ingredient'):
            row = rows.get(line.pk, {})
            line.received = to_dec(row.get('received', line.packs), line.ingredient.name)
            line.price = to_int(row.get('price', line.price), line.ingredient.name, 0, 10**8)
            line.expires = to_date(row.get('expires'))
            line.save()
            if not line.received:
                continue
            unit = Decimal(line.price) / line.pack_qty
            before = line.ingredient.prices.first()
            if unit:
                if before and unit > before.unit_price * Decimal('1.1'):
                    alerts.append(f'{line.ingredient.name} +{round((unit / before.unit_price - 1) * 100)}%')
                PricePoint.objects.create(ingredient=line.ingredient, supplier=order.supplier, unit_price=unit)
            restock(line.ingredient, line.received * line.pack_qty, unit or line.ingredient.cost, request.user, expires=line.expires, note=f'OC {order.pk} · {order.supplier.name}')
        order.status, order.received_at, order.receiver = 'received', now, request.user
        order.save()
        if data.get('number') or data.get('invoice_total'):
            Bill.objects.create(kind='food', supplier=order.supplier, order=order, number=to_text(data.get('number'), 'Factura', 30), description=f'Orden de compra {order.pk}',
                                due=timezone.localdate() + timedelta(days=order.supplier.terms_days), total=to_int(data.get('invoice_total'), 'Total factura', 1))
        refresh_availability()
        audit(request.user, 'Compra recibida', f'OC {order.pk} · {order.supplier.name}')
        return {'alerts': alerts}
    else:
        raise ValueError('La orden no permite esa acción.')
    order.save()


@api('purchasing')
def prices(request, data):
    """Comparativa por insumo y alzas de los últimos 90 días."""
    today, table = timezone.localdate(), defaultdict(lambda: defaultdict(list))
    for p in PricePoint.objects.filter(at__gte=today - timedelta(days=365)).order_by('at', 'id').select_related('supplier', 'ingredient'):
        table[p.ingredient][p.supplier.name].append(p)
    rows = []
    for item, suppliers in table.items():
        points = sorted((p for ps in suppliers.values() for p in ps), key=lambda p: (p.at, p.pk))
        latest = [{'supplier': name, 'price': round(ps[-1].unit_price * item.pack_qty), 'at': ps[-1].at} for name, ps in suppliers.items()]
        best = min(latest, key=lambda x: x['price'])
        change = float(points[-1].unit_price / points[-2].unit_price - 1) * 100 if len(points) > 1 and points[-2].unit_price else 0
        rows.append({'id': item.pk, 'name': item.name, 'pack': item.pack_name, 'suppliers': sorted(latest, key=lambda x: x['price']), 'best': best['supplier'],
                     'change': round(change, 1), 'history': [round(p.unit_price * item.pack_qty) for p in points[-12:]]})
    score = []
    for s in Supplier.objects.filter(active=True).prefetch_related('orders__lines'):
        done = [o for o in s.orders.all() if o.status in ('received', 'reviewed')]
        if done:
            on_time = sum(1 for o in done if not o.expected or timezone.localtime(o.received_at).date() <= o.expected)
            lines = [l for o in done for l in o.lines.all()]
            complete = sum(1 for l in lines if (l.received or 0) >= l.packs)
            score.append({'name': s.name, 'orders': len(done), 'on_time': round(on_time / len(done) * 100), 'complete': round(complete / len(lines) * 100) if lines else 0})
    return {'rows': sorted(rows, key=lambda r: -r['change']), 'score': score}


@api('purchasing', 'finance', bump=('finance',), methods=('POST',))
def pay_bill(request, data, pk):
    need(request.user, 'finance')
    toggle_paid(Bill.objects.get(pk=pk), data, request.user)


@api('finance', bump=('finance',), methods=('POST',))
def pay_bills(request, data):
    """Marca varios documentos como pagados con la misma fecha y medio."""
    rows = list(Bill.objects.filter(pk__in=data.get('ids') or [], paid_at=None, void_at=None))
    if not rows:
        raise ValueError('Selecciona documentos por pagar.')
    for bill in rows:
        toggle_paid(bill, data, request.user)
    return {'count': len(rows), 'total': sum(b.total for b in rows)}


def toggle_paid(bill, data, user):
    if bill.void_at:
        raise ValueError('El documento está anulado.')
    bill.paid_at = None if bill.paid_at else to_date(data.get('date')) or timezone.localdate()
    if bill.paid_at and data.get('method') in dict(PAY_METHODS):
        bill.pay_method = data['method']
    bill.save(update_fields=['paid_at', 'pay_method'])
    if bill.paid_at and bill.monthly:
        year, month = bill.due.year + bill.due.month // 12, bill.due.month % 12 + 1
        due = bill.due.replace(year=year, month=month, day=min(bill.due.day, 28))
        if not Bill.objects.filter(kind=bill.kind, description=bill.description, supplier=bill.supplier, due=due).exists():
            Bill.objects.create(kind=bill.kind, center=bill.center, supplier=bill.supplier, description=bill.description, date=due, due=due, total=bill.total, monthly=True)
    audit(user, 'Factura pagada' if bill.paid_at else 'Pago revertido', f'{bill.description or bill.number} ${bill.total}')


# --- Facturas y gastos -------------------------------------------------------------

def bill_dict(b):
    who = lambda u: (u.get_full_name() or u.username) if u else ''
    return {'id': b.pk, 'kind': b.kind, 'kind_name': b.get_kind_display(), 'supplier': b.supplier_id, 'supplier_name': b.supplier.name if b.supplier else '', 'order': b.order_id,
            'doc_type': b.doc_type, 'doc_name': b.get_doc_type_display(), 'number': b.number, 'description': b.description, 'date': b.date, 'due': b.due, 'net': b.net, 'tax': b.tax,
            'calculated': b.calculated, 'total': b.total, 'extra_taxes': b.extra_taxes, 'center': b.center, 'monthly': b.monthly, 'pay_method': b.pay_method, 'pay_name': b.get_pay_method_display(),
            'paid_at': b.paid_at, 'note': b.note, 'receiver': b.receiver_id, 'receiver_name': who(b.receiver), 'user_name': who(b.user), 'created': b.created,
            'void': bool(b.void_at), 'void_reason': b.void_reason, 'file': f'/api/purchasing/bills/{b.pk}/archivo' if b.file else '',
            'lines': [{'id': l.pk, 'ingredient': l.ingredient_id, 'description': l.description, 'kind': l.kind, 'qty': l.qty, 'unit_name': l.unit_name, 'factor': l.factor, 'price': l.price,
                       'net': l.net, 'taxes': l.taxes, 'expires': l.expires, 'stocked': l.stocked} for l in b.lines.all()]}


@api('purchasing', 'finance', bump=('stock', 'finance'))
def bills(request, data):
    if request.method == 'POST':
        need(request.user, 'purchasing')
        return bill_dict(save_bill(data, request.user))
    rows = Bill.objects.select_related('supplier', 'receiver', 'user').prefetch_related('lines').order_by('-date', '-id')
    if data.get('from'):
        start, end = to_date(data['from'], 'Desde', True), to_date(data.get('to') or data['from'], 'Hasta', True)
        # Lo pendiente de pago siempre se ve, aunque sea anterior al período.
        rows = rows.filter(Q(date__gte=start, date__lte=end) | Q(paid_at=None, void_at=None))
    return {'rows': [bill_dict(b) for b in rows[:1000]]}


@api('purchasing', 'finance', 'stock')
def meta(request, data):
    """Listas fijas que usan los formularios de compras."""
    return {'taxes': [{'id': k, 'name': n, 'rate': r} for k, n, r in TAXES],
            'pay_methods': PAY_METHODS, 'doc_types': Bill.DOC_TYPES, 'kinds': Bill.KINDS, 'centers': Bill.CENTERS}


def save_bill(data, user):
    bill = Bill.objects.get(pk=data['id']) if data.get('id') else Bill(user=user)
    if bill.void_at:
        raise ValueError('El documento está anulado.')
    if bill.paid_at:
        raise ValueError('El documento ya está pagado. Deshaz el pago para corregirlo.')
    raw = data.get('lines') or []
    if not raw:
        raise ValueError('Agrega al menos un insumo o un gasto.')
    if data.get('doc_type') not in dict(Bill.DOC_TYPES):
        raise ValueError('Selecciona el tipo de documento.')
    supplier = Supplier.objects.get(pk=data['supplier']) if data.get('supplier') else None
    if not supplier and any(r.get('ingredient') for r in raw):
        raise ValueError('Selecciona el proveedor.')
    order = PurchaseOrder.objects.get(pk=data['order']) if data.get('order') else None
    if order and supplier and order.supplier_id != supplier.pk:
        raise ValueError('La orden de compra es de otro proveedor.')
    number = to_text(data.get('number'), 'Número de documento', 30, data['doc_type'] in ('factura', 'exenta'))
    if number and supplier and Bill.objects.filter(supplier=supplier, doc_type=data['doc_type'], number=number, void_at=None).exclude(pk=bill.pk).exists():
        raise ValueError(f'Ya registraste el documento {number} de {supplier.name}.')
    had_stock = bill.pk and bill.lines.filter(stocked=True).exists()
    if had_stock:
        unstock(bill, user)
    exempt, lines, taxes = data['doc_type'] == 'exenta', [], defaultdict(Decimal)
    for row in raw:
        item = Ingredient.objects.get(pk=row['ingredient']) if row.get('ingredient') else None
        name = item.name if item else to_text(row.get('description'), 'Descripción del gasto', 140, True)
        factor, unit = {'pack': (item.pack_qty, item.pack_name), 'base': (Decimal(1), item.unit),
                        'kilo': (Decimal(1000), 'L' if item.unit == 'ml' else 'kg')}.get(row.get('unit') or 'pack', (item.pack_qty, item.pack_name)) if item else (Decimal(1), 'un')
        qty, price = to_dec(row.get('qty'), name, True), to_dec(row.get('price') or 0, name)
        net, keys = round(qty * price), [] if exempt else clean(row.get('taxes'))
        for key in keys:
            taxes[key] += Decimal(str(RATES[key])) * net
        kind = 'food' if item else row.get('kind') or 'other'
        if kind not in dict(Bill.KINDS):
            raise ValueError(f'{name}: selecciona el tipo de gasto.')
        lines.append(BillLine(ingredient=item, description=name, kind=kind, qty=qty, unit_name=unit, factor=factor, price=price, net=net, taxes=keys, expires=to_date(row.get('expires'))))
    extra = [{'name': to_text(e.get('name'), 'Impuesto adicional', 60, True), 'amount': to_int(e.get('amount') or 0, 'Impuesto adicional', 0, 10**9)} for e in data.get('extra_taxes') or []]
    bill.net, bill.tax, bill.extra_taxes = sum(l.net for l in lines), sum(round(v) for v in taxes.values()), extra
    bill.calculated = bill.net + bill.tax + sum(e['amount'] for e in extra)
    bill.total = to_int(data['total'], 'Total del documento', 1, 10**9) if data.get('total') else bill.calculated
    if bill.total < 1:
        raise ValueError('El documento debe tener un total mayor que cero.')
    bill.kind = 'food' if any(l.ingredient for l in lines) else lines[0].kind
    bill.supplier, bill.order, bill.doc_type, bill.number = supplier, order, data['doc_type'], number
    bill.date = to_date(data.get('date'), 'Fecha de emisión', True)
    bill.due = to_date(data.get('due')) or bill.date + timedelta(days=supplier.terms_days if supplier else 0)
    if bill.due < bill.date:
        raise ValueError('El vencimiento no puede ser anterior a la emisión.')
    bill.pay_method, bill.center, bill.monthly = data.get('pay_method') or '', data.get('center') or '', bool(data.get('monthly'))
    bill.note, bill.receiver_id = to_text(data.get('note'), 'Observaciones', 400), to_int(data['receiver'], 'Quien recibe') if data.get('receiver') else user.pk
    bill.description = to_text(data.get('description'), 'Descripción', 140) or ', '.join(l.description for l in lines)[:140]
    bill.full_clean(exclude=['file'])
    bill.save()
    bill.lines.all().delete()
    for line in lines:
        line.bill = bill
        line.save()
    # Una orden ya recibida por su cuenta movió bodega: la factura solo se asocia.
    if data.get('stock_in', True) and (had_stock or not order or order.status in OPEN):
        stock_bill(bill, user)
        if order and order.status in OPEN:
            got = defaultdict(Decimal)
            for l in lines:
                if l.ingredient_id:
                    got[l.ingredient_id] += l.qty * l.factor
            for ol in order.lines.all():
                ol.received = got.get(ol.ingredient_id, Decimal(0)) / ol.pack_qty
                ol.save(update_fields=['received'])
            order.status, order.received_at, order.receiver_id = 'received', timezone.now(), bill.receiver_id
            order.save()
    if data.get('paid') and not bill.paid_at:
        need(user, 'finance', 'purchasing')
        toggle_paid(bill, {'date': bill.date}, user)
    refresh_availability()
    audit(user, 'Documento corregido' if data.get('id') else 'Documento registrado', f'{bill.get_doc_type_display()} {number} · {supplier or bill.description} · ${bill.total}')
    return bill


def stock_bill(bill, user):
    for line in bill.lines.filter(ingredient__isnull=False, stocked=False).select_related('ingredient'):
        item, unit = line.ingredient, line.price / line.factor
        if unit:
            PricePoint.objects.create(ingredient=item, supplier=bill.supplier, unit_price=unit, at=bill.date)
        restock(item, line.qty * line.factor, unit or item.cost, user, expires=line.expires, note=f'{bill.get_doc_type_display()} {bill.number} · {bill.supplier.name}')
        bill.supplier.items.add(item)
        if not item.supplier_id:
            Ingredient.objects.filter(pk=item.pk).update(supplier=bill.supplier)
        line.stocked = True
        line.save(update_fields=['stocked'])


def unstock(bill, user):
    """Revierte lo ingresado por el documento y su efecto en el costo promedio."""
    for line in bill.lines.filter(stocked=True).select_related('ingredient'):
        item, qty, unit = line.ingredient, line.qty * line.factor, line.price / line.factor
        left = item.stock - qty
        if left > 0 and unit:
            cost = (item.stock * item.cost - qty * unit) / left
            if cost > 0:
                item.cost = cost
                item.save(update_fields=['cost'])
        move(item, Movement.BUY, -qty, user, cost=unit, note=f'Corrección documento {bill.number}')
        point = PricePoint.objects.filter(ingredient=item, supplier=bill.supplier, at=bill.date).first()
        if point:
            point.delete()
        line.stocked = False
        line.save(update_fields=['stocked'])


@api('purchasing', 'finance', bump=('stock', 'finance'))
def bill_action(request, data, pk, action):
    if request.method == 'GET':
        return bill_file(pk)
    need(request.user, 'purchasing')
    bill = Bill.objects.select_related('supplier', 'order').get(pk=pk)
    if bill.void_at:
        raise ValueError('El documento ya está anulado.')
    if action == 'void':
        if bill.paid_at:
            raise ValueError('El documento está pagado. Deshaz el pago antes de anularlo.')
        moved = bill.lines.filter(stocked=True).exists()
        unstock(bill, request.user)
        bill.void_at, bill.void_reason = timezone.now(), to_text(data.get('reason'), 'Motivo', 140, True)
        bill.save(update_fields=['void_at', 'void_reason'])
        if bill.order and moved:
            bill.order.status, bill.order.received_at = 'sent', None
            bill.order.save(update_fields=['status', 'received_at'])
        refresh_availability()
        audit(request.user, 'Documento anulado', f'{bill.number} · {bill.void_reason}')
    elif action == 'stock':
        if bill.order and bill.order.status in ('received', 'reviewed'):
            raise ValueError('La orden asociada ya ingresó a bodega.')
        stock_bill(bill, request.user)
        refresh_availability()
    elif action == 'archivo':
        upload = request.FILES.get('file')
        if not upload or upload.size > 8 * 1024 * 1024:
            raise ValueError('Adjunta un archivo de hasta 8 MB.')
        head = upload.read(4)
        upload.seek(0)
        ext = next((e for magic, e in {b'\xff\xd8\xff': 'jpg', b'\x89PNG': 'png', b'RIFF': 'webp', b'%PDF': 'pdf'}.items() if head.startswith(magic)), None)
        if not ext:
            raise ValueError('Usa una foto (JPG, PNG, WebP) o un PDF.')
        if bill.file:
            bill.file.delete(save=False)
        bill.file.save(f'{pk}-{secrets.token_hex(8)}.{ext}', upload)
    else:
        raise ValueError('Acción desconocida.')
    return bill_dict(bill)


def bill_file(pk):
    """El documento se entrega solo a quien tiene permiso, no como archivo público."""
    bill = Bill.objects.get(pk=pk)
    if not bill.file:
        raise ValueError('El documento no tiene archivo adjunto.')
    response = FileResponse(bill.file.open('rb'))
    response['X-Content-Type-Options'] = 'nosniff'
    return response
