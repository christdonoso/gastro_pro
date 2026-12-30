"""Páginas que abre el cliente con el QR: carta, cuenta, fidelización, y encuesta."""
from collections import defaultdict
from datetime import time, timedelta
from io import BytesIO
from zlib import crc32

import qrcode
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import ensure_csrf_cookie
from qrcode.image.svg import SvgPathImage

from apps.crm import services as loyalty
from apps.crm.models import Customer, PointEntry, Survey
from apps.menu.api import category_dict, combos, group_rows, pictures, product_dict
from apps.menu.carta import style
from apps.menu.models import Category, Picture, Product, on_schedule
from apps.salon import services
from apps.salon.models import Line, Order, Table

from .http import api, throttle, to_date, to_int, to_phone, to_text
from .models import Config, Pulse
from .pdf import receipt

OPEN_AFTER_CLOSE = timedelta(hours=24)


def absolute(request, path):
    base = Config.get().public_url.rstrip('/')
    return f'{base}{path}' if base else request.build_absolute_uri(path)


def qr_svg(url):
    out = BytesIO()
    qrcode.make(url, image_factory=SvgPathImage, box_size=10, border=2).save(out)
    return out.getvalue().decode().split('?>', 1)[-1]


def client_ip(request):
    return request.META.get('REMOTE_ADDR', '')


def money(value):
    return f'$ {int(value):,}'.replace(',', '.')


def bill_order(token):
    order = get_object_or_404(Order.objects.select_related('table', 'customer', 'waiter'), token=token)
    if order.status == Order.VOID or (order.closed_at and timezone.now() - order.closed_at > OPEN_AFTER_CLOSE):
        raise Http404
    return order


def bill_seat(request, order):
    """Cuenta separada que pide el enlace (`?cuenta=2`). Sin ella, es la precuenta de toda la mesa."""
    raw = request.GET.get('cuenta')
    if raw is None:
        return None
    if raw not in {'0', *(str(a['n']) for a in order.accounts)}:
        raise Http404
    return int(raw)


def seat_sales(order, seat):
    """Cobros que corresponden solo a esa cuenta."""
    return [s for s in order.sales.filter(voided_at=None).prefetch_related('lines__line') if {l.line.seat if l.line else None for l in s.lines.all()} == {seat}]


def bill_lines(rows, everything):
    """Detalle para el cliente. Un combo se muestra como lo compró, salvo que sus productos estén en cuentas distintas."""
    whole, out, seen = defaultdict(int), [], defaultdict(list)
    for r in everything:
        whole[r['line'].combo_key] += 1
    for r in rows:
        seen[r['line'].combo_key].append(r)
    for r in rows:
        line, group = r['line'], seen[r['line'].combo_key]
        if line.combo_key and len(group) == whole[line.combo_key]:
            if group[0] is r:
                parts = [' '.join([g['line'].name, *(f"({m['name']})" for m in g['line'].mods)]) for g in group]
                out.append({'name': line.combo.name, 'qty': 1, 'mods': ', '.join(f'{parts.count(p)} × {p}' for p in dict.fromkeys(parts)), 'gross': sum(g['gross'] for g in group), 'net': sum(g['net'] for g in group),
                            'promo': '', 'paid': all(g['due'] == 0 for g in group) and any(g['line'].paid for g in group)})
            continue
        note = 'Cortesía' if line.base_price and not line.price else 'Precio especial' if line.base_price is not None else line.combo.name if line.combo_id else line.promo.name if line.promo_id else ''
        out.append({'name': line.name, 'qty': line.qty, 'mods': ', '.join(m['name'] for m in line.mods), 'gross': r['gross'], 'net': r['net'], 'promo': note, 'paid': r['due'] == 0 and line.paid > 0})
    return out


def bill_data(order, seat=None):
    # Las promociones se calculan con la mesa completa y después se separa la cuenta: así las cuentas suman lo mismo que la mesa.
    config, rows = Config.get(), services.price_order(order, list(order.lines.select_related('promo', 'product', 'combo')))
    everything = rows
    data = {} if seat is None else seat_data(order, seat, rows, config)
    if seat is not None:
        rows = [r for r in rows if r['line'].seat == seat]
    net, gross = sum(r['net'] for r in rows), sum(r['gross'] for r in rows)
    closed = order.status == Order.CLOSED
    sales = list(order.sales.filter(voided_at=None))
    due = sum(r['due'] for r in rows)
    tip = services.round_div(due * config.tip_rate, 100)
    split = [{'name': name, 'total': sum(r['net'] for r in rows if r['line'].seat == n)} for n, name in [*((a['n'], a['name']) for a in order.accounts), (0, 'General')]] if order.accounts else []
    out = {
        'title': order.title, 'closed': closed, 'opened_at': order.opened_at, 'guests': order.guests,
        'waiter': (order.waiter.first_name or order.waiter.username) if order.waiter else '', 'accounts': [a for a in split if a['total']], 'address': config.address,
        'lines': bill_lines(rows, everything),
        'gross': gross, 'discount': gross - net, 'net': net, 'due': due, 'tip_rate': config.tip_rate, 'tip': tip, 'total': due + tip,
        'paid_total': sum(s.total for s in sales), 'paid_tip': sum(s.tip for s in sales), 'paid_discount': sum(s.discount for s in sales),
        'called': order.call, 'survey': order.surveys.filter(seat=seat).exists(), 'review_url': config.review_url, **data,
    }
    out.update(loyalty_data(order, seat, everything, out['closed'], due))
    out['total'] -= out['member']['use'] if out['member'] else 0
    return out


def loyalty_data(order, seat, rows, closed, due):
    """Puntos de quien mira esta precuenta: el cliente de la mesa o el de su cuenta separada."""
    if seat is None:
        customer, redeem = order.customer, order.redeem
        own = {m.seat for m in order.members.all()}
        base = sum(r['due'] for r in rows if r['line'].seat not in own)  # lo de cada cuenta con cliente propio es de ese cliente
    else:
        member = loyalty.member_of(order, seat)
        customer, redeem, base = member and member.customer, bool(member and member.redeem), due
    waiting = sum(points for _, points in loyalty.pending(order, seat))
    use = min(customer.points, due) if customer and redeem and not closed else 0
    earned = 0
    if customer:
        entries = PointEntry.objects.filter(sale__order=order, sale__voided_at=None, customer=customer, seat=seat, points__gt=0)
        earned = sum(e.points for e in entries) or (sum(s.points_earned for s in order.sales.filter(voided_at=None, customer=customer, entries=None)) if seat is None else 0)
    return {
        'will_earn': loyalty.points_for(max(0, base - use)) + waiting, 'earned': earned, 'joinable': not closed or bool(waiting),
        'covered': bool(seat is not None and closed and not customer and not waiting and order.customer_id),
        'member': {'name': '' if customer.nameless else customer.name.split()[0], 'nameless': customer.nameless, 'points': customer.points, 'redeem': redeem, 'use': use,
                   'leave': not earned and not closed} if customer else None,
    }


def seat_data(order, seat, rows, config):
    """Lo que cambia cuando la precuenta es de una sola cuenta."""
    account = next((a for a in order.accounts if a['n'] == seat), {'name': 'General', 'pax': 1})
    mine = [r for r in rows if r['line'].seat == seat]
    closed, sales = bool(mine) and not any(r['due'] for r in mine), seat_sales(order, seat)
    own = sum(s.subtotal for s in sales) == sum(r['line'].paid for r in mine)  # si se pagó mezclada con otras, la propina no se puede separar
    known = closed and own and bool(sales)
    return {
        'title': f"{order.title} · {account['name']}", 'guests': account['pax'], 'accounts': [], 'closed': closed,
        'paid_total': sum(s.total for s in sales) if known else sum(r['line'].paid for r in mine), 'paid_tip': sum(s.tip for s in sales) if known else 0,
        'paid_discount': sum(s.discount for s in sales) if known else 0,
    }


@ensure_csrf_cookie
def bill_page(request, token):
    order = bill_order(token)
    return render(request, 'public/cuenta.html', {'config': Config.get(), 'token': token, 'data': bill_data(order, bill_seat(request, order))})


@api(public=True, methods=('GET',))
def bill_state(request, data, token):
    order = bill_order(token)
    return bill_data(order, bill_seat(request, order))


def bill_pdf(request, token):
    order = bill_order(token)
    return order_pdf(order, bill_seat(request, order))


def order_pdf(order, seat=None):
    config, d = Config.get(), bill_data(order, seat)
    rows = [('center', config.restaurant_name, '', 14, True)]
    rows += [('center', t, '', 8, False) for t in (config.legal_name, f'RUT {config.rut}' if config.rut else '', config.address) if t]
    rows += [('gap', '', '', 6, False), ('pair', d['title'], timezone.localtime().strftime('%d-%m-%Y %H.%M'), 9, False),
             ('pair', f"{d['guests']} persona{'s' if d['guests'] != 1 else ''}", f"Atiende {d['waiter']}" if d['waiter'] else '', 9, False), ('rule', '', '', 6, False)]
    for line in d['lines']:
        rows.append(('pair', f"{line['qty']} x {line['name']}", money(line['gross']), 9, False))
        if line['mods']:
            rows.append(('text', f"   {line['mods']}", '', 7.5, False))
    rows += [('rule', '', '', 6, False), ('pair', 'Subtotal', money(d['gross']), 9, False)]
    discount = d['discount'] + d['paid_discount']
    if discount:
        rows.append(('pair', 'Descuentos', '-' + money(discount), 9, False))
    if d['closed']:
        rows += [('pair', 'Propina', money(d['paid_tip']), 9, False), ('pair', 'Total pagado', money(d['paid_total']), 12, True)]
    else:
        if d['due'] != d['net']:
            rows.append(('pair', 'Pagado', '-' + money(d['net'] - d['due']), 9, False))
        rows += [('pair', 'Total consumo', money(d['due']), 12, True), ('pair', f"Propina sugerida {d['tip_rate']}%", money(d['tip']), 9, False),
                 *([('pair', 'Puntos por canjear', '-' + money(d['member']['use']), 9, False)] if d['member'] and d['member']['use'] else []),
                 ('pair', 'Total con propina', money(d['total']), 11, True), ('text', 'La propina es voluntaria.', '', 7.5, False)]
    rows += [('gap', '', '', 8, False), ('center', 'Detalle informativo.', '', 7.5, False)]
    response = HttpResponse(receipt(rows), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="cuenta-{order.pk}.pdf"'
    return response


@api(public=True, bump=('salon',), methods=('POST',))
def bill_action(request, data, token, action):
    throttle(f'pub:{client_ip(request)}:{token}', 30, 300)
    order = bill_order(token)
    seat = bill_seat(request, order)
    data_now = lambda **extra: {**bill_data(bill_order(token), seat), **extra}
    member = loyalty.member_of(order, seat) if seat is not None else None
    customer = member.customer if member else order.customer if seat is None else None
    if action in ('join', 'register'):
        throttle(f'tel:{token}', 12, 600)  # el saldo se consulta con el celular: no se puede probar números al azar
        if action == 'register' and customer and customer.nameless and not data.get('phone'):
            phone = customer.phone
        else:
            phone = to_phone(data.get('phone'), required=True)
        if customer and customer.phone != phone:
            raise ValueError('Esta cuenta ya tiene un cliente asociado.')
        if not customer and not bill_data(order, seat)['joinable']:
            raise ValueError('Los puntos de esta cuenta ya se entregaron.')
        found = Customer.objects.filter(phone=phone).first()
        if action == 'join' and not found:
            return data_now(unknown=True)
        if action == 'register' and (not found or found.nameless):  # nadie puede cambiar desde el QR los datos de un cliente ya registrado
            found = register(found or Customer(phone=phone), data)
        link(order, seat, found)
        loyalty.credit(order, found, seat)
        Pulse.bump('crm')
    elif action == 'leave':
        now = bill_data(order, seat)
        if not customer or not now['member']['leave']:
            raise ValueError('Los puntos de esta cuenta ya se entregaron.')
        link(order, seat, None)
    elif action == 'redeem':
        if not customer or order.status not in Order.LIVE:
            raise ValueError('Ingresa tu celular para usar tus puntos.')
        if data.get('on') and not customer.points:
            raise ValueError('Aún no tienes puntos para usar.')
        holder = member or order
        holder.redeem = bool(data.get('on'))
        holder.save(update_fields=['redeem'])
    elif action == 'survey':
        if order.surveys.filter(seat=seat).exists():
            raise ValueError('Ya recibimos tu opinión. ¡Gracias!')
        if not order.lines.exists():
            raise ValueError('Podrás opinar cuando tengas consumos.')
        Survey.objects.create(order=order, seat=seat, rating=to_int(data.get('rating'), 'Nota', 1, 5),
                              service=to_int(data['service'], 'Nota de la atención', 1, 5) if data.get('service') else None, comment=to_text(data.get('comment'), 'Comentario', 500))
        Pulse.bump('crm')
    else:
        raise ValueError('Acción desconocida.')
    return data_now()


def register(customer, data):
    customer.name = to_text(data.get('name'), 'Nombre', 80, True)
    customer.birthday = to_date(data.get('birthday'), 'Fecha de nacimiento') or customer.birthday
    if customer.birthday and not timezone.localdate().year - 120 <= customer.birthday.year or customer.birthday and customer.birthday > timezone.localdate():
        raise ValueError('Revisa tu fecha de nacimiento.')
    customer.email = to_text(data.get('email'), 'Correo', 254) or customer.email
    if customer.email:
        try:
            validate_email(customer.email)
        except ValidationError:
            raise ValueError('Revisa tu correo.') from None
    customer.marketing = customer.marketing or bool(data.get('marketing'))
    customer.save()
    return customer


def link(order, seat, customer):
    """Asocia (o suelta) al cliente de la mesa o de una cuenta separada."""
    if seat is None:
        if order.customer != customer:
            order.customer, order.redeem = customer, False
            order.save(update_fields=['customer', 'redeem'])
    elif customer:
        order.members.get_or_create(seat=seat, defaults={'customer': customer})
    else:
        order.members.filter(seat=seat).delete()


# --- Carta QR -------------------------------------------------------------------

@xframe_options_sameorigin  # la configuración la muestra como vista previa
@ensure_csrf_cookie
def menu_page(request, token=None):
    table = get_object_or_404(Table.objects.select_related('room'), token=token) if token else None
    return render(request, 'public/carta.html', {'config': Config.get(), 'table': table, 'token': token or '', 'data': menu_data(table), 'look': style(Config.get())})


def menu_popup(config, look, now, shown):
    """Aviso emergente, solo en sus días y horas. `key` cambia al editarlo, para que se vuelva a mostrar."""
    hours = [time.fromisoformat(v) if v else None for v in (look['pop_start'], look['pop_end'])]
    image = Picture.objects.filter(kind=Picture.POPUP).first()
    if not look['pop_on'] or not (image or look['pop_title'] or look['pop_text']) or not on_schedule(look['pop_days'], *hours, now):
        return None
    out = {'title': look['pop_title'], 'text': look['pop_text'], 'image': image.image.url if image else '', 'product': look['pop_product'] if look['pop_product'] in shown else None}
    return {**out, 'key': f'{crc32(repr(out).encode()):x}'}


def menu_data(table):
    promos = services.live_promotions(table.room.channel if table else 'salon')
    config, now = Config.get(), timezone.localtime()
    look, shown = style(config), {c.pk: c for c in Category.objects.all() if c.on_menu(now)}
    rows = Product.objects.filter(active=True, category__in=shown)
    if not look['sold_out']:
        rows = rows.filter(paused=False, stock_out=False)
    products, found = [], combos()
    for p in rows.prefetch_related(*Product.ASKS):
        row = product_dict(p, promos, found)
        ready = row['available']
        if not ready and not look['sold_out']:
            continue  # combo fuera de su horario
        for private in ('bonus', 'station', 'paused', 'stock_out', 'available', 'cook', 'track_stock', 'off_hours', 'saves', 'days', 'start', 'end'):
            row.pop(private, None)
        products.append({**row, 'out': not ready})
    used, ids = {p['category'] for p in products}, {p['id'] for p in products}
    rank = {pk: n for n, pk in enumerate(config.featured_order)}
    stars = sorted((p['id'] for p in products if p['featured'] and not p['out']), key=lambda pk: rank.get(pk, 999))
    order = table.orders.filter(status__in=Order.LIVE).first() if table else None
    images = pictures()
    one = {k: images[k][0]['url'] if images[k] else '' for k in (Picture.LOGO, Picture.BACK)}
    return {'categories': [{k: v for k, v in category_dict(c).items() if k not in ('visible', 'days', 'start', 'end')} for c in shown.values() if c.pk in used],
            'products': products, 'groups': group_rows(), 'headline': config.headline, 'welcome': config.welcome, 'address': config.address, 'stars': stars,
            'banner': {'title': config.banner_title, 'text': config.banner_text, 'product': config.banner_product if config.banner_product in ids else None} if config.banner_on else None,
            'style': {k: v for k, v in look.items() if not k.startswith('pop_')}, 'covers': [c['url'] for c in images[Picture.COVER]], 'logo': one[Picture.LOGO], 'backdrop': one[Picture.BACK],
            'popup': menu_popup(config, look, now, ids),
            'ordering': bool(table) and config.qr_ordering and services.cash_open(table.room.register_id), 'open': bool(order), 'bill': f'/c/{order.token}/' if order else ''}


@api(public=True, methods=('GET',))
def menu_state(request, data, token=None):
    return menu_data(get_object_or_404(Table.objects.select_related('room'), token=token) if token else None)


@api(public=True, bump=('salon',), methods=('POST',))
def menu_action(request, data, token, action):
    throttle(f'pub:{client_ip(request)}:{token}', 20, 300)
    table = Table.objects.select_related('room').filter(token=token).first()
    if not table:
        raise ValueError('El código de la mesa ya no es válido.')
    order = table.orders.filter(status__in=Order.LIVE).first()
    if not order:
        raise ValueError('Avísale a tu garzón para que abra la mesa y podrás pedir desde aquí.')
    if action == 'call':
        order.call, order.call_at = 'Llama al garzón', timezone.now()
    elif action == 'order':
        if not Config.get().qr_ordering:
            raise ValueError('Pide directamente a tu garzón.')
        if not services.cash_open(order.register_id):
            raise ValueError('En este momento no estamos tomando pedidos.')
        if order.lines.filter(status=Line.REQUESTED).count() > 40:
            raise ValueError('Ya hay un pedido por confirmar. Espera a tu garzón.')
        items, promos = services.clean_items(data.get('items')), services.live_promotions(order.channel)
        for item in items:
            sold = item.get('combo') or item['product']  # un combo se rige por su propia categoría
            if not sold.category.on_menu(timezone.localtime()):
                raise ValueError(f'«{sold.name}» no está disponible en este horario.')
            if not item['product'].available:
                raise ValueError(f'«{item["product"].name}» se acaba de agotar.')
        Line.objects.bulk_create([services.build_line(order, i, promos, status=Line.REQUESTED) for i in items])
        order.call, order.call_at = 'Pedido por QR para confirmar', timezone.now()
    else:
        raise ValueError('Acción desconocida.')
    order.save(update_fields=['call', 'call_at'])
