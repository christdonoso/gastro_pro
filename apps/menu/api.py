from django.utils import timezone

from apps.core.http import api, need, to_int, to_text
from apps.core.models import audit
from apps.salon.services import best_promo, live_promotions, promo_price
from apps.stock.services import Kitchen, refresh_availability, save_recipe

from . import carta
from .models import Category, Modifier, ModifierGroup, Picture, Product, Station

IMAGE_TYPES = {b'\xff\xd8\xff': 'jpg', b'\x89PNG': 'png', b'RIFF': 'webp'}


def product_dict(p, promos=()):
    promo = best_promo(p, promos) if promos else None
    return {
        'id': p.pk, 'name': p.name, 'description': p.description, 'category': p.category_id, 'station': p.station_id, 'price': p.price,
        'final': promo_price(p.price, promo), 'promo': promo.name if promo else '', 'image': p.image.url if p.image else '',
        'course': p.course, 'cook': p.cook_minutes, 'allergens': p.allergens, 'bonus': p.bonus, 'featured': p.featured,
        'available': p.available, 'paused': p.paused, 'stock_out': p.stock_out, 'groups': [g.pk for g in p.groups.all()], 'track_stock': p.track_stock, 'tags': p.tags, 'i18n': p.i18n,
    }


def category_dict(c):
    return {'id': c.pk, 'name': c.name, 'icon': c.icon, 'color': c.color, 'section': c.section, 'image': c.image.url if c.image else '', 'i18n': c.i18n,
            'visible': c.visible, 'days': c.days, 'start': c.start and f'{c.start:%H:%M}', 'end': c.end and f'{c.end:%H:%M}'}


def group_rows():
    return [{'id': g.pk, 'name': g.name, 'min': g.min_choices, 'max': g.max_choices,
             'options': [{'id': m.pk, 'name': m.name, 'price': m.price} for m in g.options.all()]}
            for g in ModifierGroup.objects.prefetch_related('options')]


@api()
def menu(request, data):
    promos = live_promotions(data.get('channel') or 'salon')
    return {
        'categories': [category_dict(c) for c in Category.objects.all()], 'stations': list(Station.objects.values('id', 'name', 'color', 'area')),
        'groups': group_rows(), 'products': [product_dict(p, promos) for p in Product.objects.filter(active=True).prefetch_related('groups')],
    }


@api('menu')
def engineering(request, data):
    """Costo, margen y popularidad de cada plato (matriz de ingeniería de menú)."""
    from datetime import timedelta
    from django.db.models import Sum
    from apps.sales.models import SaleLine
    since = timezone.now() - timedelta(days=30)
    sold = {r['product']: float(r['q']) for r in SaleLine.objects.filter(sale__voided_at=None, sale__at__gte=since).values('product').annotate(q=Sum('qty'))}
    kitchen, rows = Kitchen(), []
    for p in Product.objects.select_related('category').prefetch_related('groups'):
        cost, net = float(kitchen.product_cost(p.pk)), p.price / 1.19
        rows.append({**product_dict(p), 'active': p.active, 'cook_minutes': p.cook_minutes, 'category_name': p.category.name, 'cost': round(cost),
                     'margin': round(net - cost), 'food_cost': round(cost / net * 100, 1) if net else 0, 'sold': sold.get(p.pk, 0),
                     'has_recipe': bool(kitchen.products.get(p.pk)), 'missing_cost': kitchen.missing_cost(p.pk)})
    with_sales = [r for r in rows if r['active']]
    if with_sales:
        pop = sum(r['sold'] for r in with_sales) / len(with_sales) * 0.7
        margin = sum(r['margin'] * max(r['sold'], .001) for r in with_sales) / sum(max(r['sold'], .001) for r in with_sales)
        for r in rows:
            r['class'] = {(True, True): 'estrella', (True, False): 'popular', (False, True): 'oportunidad', (False, False): 'revisar'}[
                (r['sold'] > 0 and r['sold'] >= pop, r['margin'] >= margin)] if r['has_recipe'] else ''
    return {'rows': rows}


@api('menu', 'kitchen', 'floor', bump=('menu',), methods=('POST',))
def pause(request, data, pk):
    need(request.user, 'menu', 'kitchen')
    p = Product.objects.get(pk=pk)
    p.paused = not p.paused
    p.save(update_fields=['paused'])
    audit(request.user, 'Producto pausado' if p.paused else 'Producto reactivado', p.name)
    return {'paused': p.paused}


@api('menu', bump=('menu',), methods=('POST',))
def image(request, data, pk):
    p = Product.objects.get(pk=pk)
    upload, kind = checked_image(request)
    if p.image:
        p.image.delete(save=False)
    p.image.save(f'{pk}-{int(timezone.now().timestamp())}.{kind}', upload)
    return {'image': p.image.url}


def checked_image(request):
    upload = request.FILES.get('image')
    if not upload:
        raise ValueError('Selecciona una imagen.')
    if upload.size > 4 * 1024 * 1024:
        raise ValueError('La imagen supera los 4 MB.')
    head = upload.read(4)
    upload.seek(0)
    kind = next((ext for magic, ext in IMAGE_TYPES.items() if head.startswith(magic)), None)
    if not kind:
        raise ValueError('Usa una imagen JPG, PNG o WebP.')
    return upload, kind


@api('menu', bump=('menu',), methods=('POST',))
def category_image(request, data, pk):
    category = Category.objects.get(pk=pk)
    if 'image' in request.FILES:
        upload, kind = checked_image(request)
        if category.image:
            category.image.delete(save=False)
        category.image.save(f'categoria-{pk}-{int(timezone.now().timestamp())}.{kind}', upload)
    elif category.image:
        category.image.delete()
    return category_dict(category)


@api('menu', bump=('menu',), methods=('POST',))
def order_categories(request, data):
    for position, pk in enumerate(data.get('ids') or []):
        Category.objects.filter(pk=to_int(pk, 'Categoría')).update(position=position)
    return {}


MAX_COVERS = 8


def pictures():
    out = {kind: [] for kind, _ in Picture.KINDS}
    for p in Picture.objects.all():
        out[p.kind].append({'id': p.pk, 'url': p.image.url})
    return out


@api('menu', bump=('menu',))
def public_menu(request, data):
    """Todo lo que se configura de la carta digital: aspecto, fotos, destacados, recomendación y aviso."""
    from apps.core.models import Config
    from apps.core.public import absolute, qr_svg
    config = Config.get()
    if request.method == 'POST':
        if 'image' in request.FILES:
            kind = request.POST.get('kind')
            if kind not in dict(Picture.KINDS):
                raise ValueError('No se reconoce el tipo de imagen.')
            old = Picture.objects.filter(kind=kind)
            if kind == Picture.COVER and old.count() >= MAX_COVERS:
                raise ValueError(f'La portada admite hasta {MAX_COVERS} fotos. Quita una para agregar otra.')
            upload, ext = checked_image(request)
            if kind != Picture.COVER:
                drop(old)
            picture = Picture(kind=kind, position=old.count())
            picture.image.save(f'{kind}-{int(timezone.now().timestamp() * 1000)}.{ext}', upload)
        elif data.get('drop'):
            drop(Picture.objects.filter(pk=to_int(data['drop'], 'Imagen')))
        elif 'covers' in data:
            for position, pk in enumerate(data['covers']):
                Picture.objects.filter(pk=to_int(pk, 'Foto'), kind=Picture.COVER).update(position=position)
        else:
            for field, limit in (('headline', 160), ('welcome', 200), ('banner_title', 120), ('banner_text', 300)):
                if field in data:
                    setattr(config, field, to_text(data[field], field, limit))
            for field in ('banner_on', 'qr_ordering'):
                if field in data:
                    setattr(config, field, bool(data[field]))
            if 'banner_product' in data:
                config.banner_product = to_int(data['banner_product'], 'Producto') if data['banner_product'] else None
            if 'featured' in data:
                stars = [to_int(i, 'Destacado') for i in data['featured'] or []]
                config.featured_order = stars
                Product.objects.filter(featured=True).exclude(pk__in=stars).update(featured=False)
                Product.objects.filter(pk__in=stars).update(featured=True)
            if isinstance(data.get('style'), dict):
                config.carta = carta.clean(data['style'], carta.style(config))
            config.save()
    url, rank = absolute(request, '/carta/'), {pk: n for n, pk in enumerate(config.featured_order)}
    stars = sorted(Product.objects.filter(featured=True).values_list('pk', flat=True), key=lambda pk: rank.get(pk, 999))
    return {'url': url, 'svg': qr_svg(url), 'headline': config.headline, 'welcome': config.welcome, 'banner_on': config.banner_on, 'qr_ordering': config.qr_ordering,
            'banner_title': config.banner_title, 'banner_text': config.banner_text, 'banner_product': config.banner_product, 'featured': stars,
            'style': carta.style(config), 'pictures': pictures()}


def drop(rows):
    for picture in rows:
        picture.image.delete(save=False)
        picture.delete()


@api('menu', 'stock', 'stock_ops', bump=('menu', 'stock'))
def recipe(request, data, kind, pk):
    from apps.stock.models import Ingredient
    owner = Product.objects.get(pk=pk) if kind == 'product' else Ingredient.objects.get(pk=pk, is_prep=True)
    if request.method == 'POST':
        need(request.user, 'menu' if kind == 'product' else 'stock')
        save_recipe(owner, data.get('rows') or [], kind == 'prep')
    kitchen = Kitchen()
    rows = kitchen.products.get(pk, []) if kind == 'product' else kitchen.preps.get(pk, [])
    return {
        'name': owner.name, 'yield': owner.yield_qty if kind == 'prep' else None, 'unit': owner.unit if kind == 'prep' else None,
        'price': owner.price if kind == 'product' else None,
        'rows': [{'ingredient': r.ingredient_id, 'quantity': r.quantity, 'waste_pct': r.waste_pct} for r in rows],
        'ingredients': [{'id': i.pk, 'name': i.name, 'unit': i.unit, 'is_prep': i.is_prep, 'cost': round(float(kitchen.unit_cost(i.pk)), 4)}
                        for i in kitchen.items.values() if i.active],
    }


@api('menu', bump=('menu',), methods=('POST',))
def save_group(request, data):
    """Guarda un grupo de modificadores con todas sus opciones."""
    from apps.core.crud import signed
    group = ModifierGroup.objects.get(pk=data['id']) if data.get('id') else ModifierGroup()
    group.name = to_text(data.get('name'), 'Nombre', 60, True)
    group.min_choices = to_int(data.get('min') or 0, 'Mínimo', 0, 20)
    group.max_choices = to_int(data.get('max') or 1, 'Máximo', 1, 20)
    options = data.get('options') or []
    if group.min_choices > group.max_choices or group.min_choices > len(options):
        raise ValueError('El mínimo no puede superar el máximo ni la cantidad de opciones.')
    group.save()
    keep = []
    for row in options:
        mod = group.options.get(pk=row['id']) if row.get('id') else Modifier(group=group)
        mod.name, mod.price = to_text(row.get('name'), 'Opción', 60, True), to_int(row.get('price') or 0, 'Precio', -10**6, 10**6)
        mod.ingredient_id = row.get('ingredient') or None
        mod.quantity = signed(row.get('quantity'), 'Cantidad')
        mod.save()
        keep.append(mod.pk)
    group.options.exclude(pk__in=keep).delete()
