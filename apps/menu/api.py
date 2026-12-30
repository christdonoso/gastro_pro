from django.utils import timezone

from apps.core.http import api, can, need, to_dec, to_int, to_text, to_time
from apps.core.models import audit
from apps.salon.services import best_promo, live_promotions, promo_price
from apps.stock.services import Kitchen, refresh_availability, save_recipe

from . import carta
from .models import Category, Combo, ComboItem, Modifier, ModifierGroup, Picture, Product, Station, guess_course

IMAGE_TYPES = {b'\xff\xd8\xff': 'jpg', b'\x89PNG': 'png', b'RIFF': 'webp'}


def combos():
    """{producto: combo} con lo que incluye cada uno."""
    return {c.product_id: c for c in Combo.objects.prefetch_related(*(f'items__product__{a}' for a in Product.ASKS))}


def ask_dict(p):
    """Preguntas de un producto: `only` limita las opciones de una variedad y `no` son las agotadas."""
    return {'groups': [g.pk for g, _ in p.asks()], 'only': {r.group_id: r.only for r in p.recipe.all() if r.group_id and r.only}, 'no': p.options_out}


def product_dict(p, promos=(), found=None):
    combo = (found or {}).get(p.pk)
    promo = best_promo(p, promos) if promos and not combo else None
    extra = {}
    if combo:
        live, items = combo.live(timezone.localtime()), list(combo.items.all())
        extra = {'available': p.available and live, 'off_hours': not live, 'saves': max(0, sum(i.product.price * i.qty for i in items) - p.price),
                 'combo': [{'product': i.product_id, 'name': i.product.name, 'qty': i.qty, **ask_dict(i.product)} for i in items],
                 'days': combo.days, 'start': combo.start and f'{combo.start:%H:%M}', 'end': combo.end and f'{combo.end:%H:%M}'}
    return {
        'id': p.pk, 'name': p.name, 'description': p.description, 'category': p.category_id, 'station': p.station_id, 'price': p.price,
        'final': promo_price(p.price, promo), 'promo': promo.name if promo else '', 'image': p.image.url if p.image else '',
        'course': p.course, 'cook': p.cook_minutes, 'allergens': p.allergens, 'bonus': p.bonus, 'featured': p.featured,
        'available': p.available, 'paused': p.paused, 'stock_out': p.stock_out, **ask_dict(p), 'track_stock': p.track_stock, 'tags': p.tags, 'i18n': p.i18n, **extra,
    }


def category_dict(c):
    return {'id': c.pk, 'name': c.name, 'icon': c.icon, 'color': c.color, 'section': c.section, 'image': c.image.url if c.image else '', 'i18n': c.i18n,
            'visible': c.visible, 'days': c.days, 'start': c.start and f'{c.start:%H:%M}', 'end': c.end and f'{c.end:%H:%M}'}


def group_rows():
    return [{'id': g.pk, 'name': g.name, 'min': g.min_choices, 'max': g.max_choices, 'variety': g.variety,
             'options': [{'id': m.pk, 'name': m.name, 'price': m.price} for m in g.options.all()]}
            for g in ModifierGroup.objects.prefetch_related('options')]


@api()
def menu(request, data):
    promos, found = live_promotions(data.get('channel') or 'salon'), combos()
    return {
        'categories': [category_dict(c) for c in Category.objects.all()], 'stations': list(Station.objects.values('id', 'name', 'color', 'area')),
        'groups': group_rows(), 'products': [product_dict(p, promos, found) for p in Product.objects.filter(active=True).prefetch_related(*Product.ASKS)],
    }


@api('menu')
def engineering(request, data):
    """Costo, margen y popularidad de cada plato (matriz de ingeniería de menú)."""
    from datetime import timedelta
    from django.db.models import Count, Sum
    from apps.sales.models import SaleLine
    since = timezone.now() - timedelta(days=30)
    sold = {r['product']: float(r['q']) for r in SaleLine.objects.filter(sale__voided_at=None, sale__at__gte=since).values('product').annotate(q=Sum('qty'))}
    bundles = SaleLine.objects.filter(sale__voided_at=None, sale__at__gte=since, line__combo__isnull=False).values('line__combo').annotate(n=Count('line__combo_key', distinct=True))
    sold |= {r['line__combo']: r['n'] for r in bundles}
    kitchen, rows, found = Kitchen(), [], combos()
    for p in Product.objects.select_related('category').prefetch_related(*Product.ASKS):
        cost, net = float(kitchen.product_cost(p.pk)), p.price / 1.19
        rows.append({**product_dict(p, found=found), 'active': p.active, 'cook_minutes': p.cook_minutes, 'category_name': p.category.name, 'cost': round(cost),
                     'margin': round(net - cost), 'food_cost': round(cost / net * 100, 1) if net else 0, 'sold': sold.get(p.pk, 0),
                     'has_recipe': all(kitchen.products.get(k) for k, _ in kitchen.combos.get(p.pk) or [(p.pk, 1)]), 'missing_cost': kitchen.missing_cost(p.pk)})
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
    p.paused = not data['on'] if 'on' in data else not p.paused
    if data.get('on') and can(request.user, 'menu'):
        p.active = True
    p.save(update_fields=['paused', 'active'])
    refresh_availability()  # los combos que lo incluyen dependen de él
    audit(request.user, 'Producto pausado' if p.paused else 'Producto reactivado', p.name)
    return {'paused': p.paused, 'active': p.active}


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
        'rows': [{'ingredient': r.ingredient_id, 'group': r.group_id, 'only': r.only, 'quantity': r.quantity, 'waste_pct': r.waste_pct} for r in rows],
        'ingredients': [{'id': i.pk, 'name': i.name, 'unit': i.unit, 'is_prep': i.is_prep, 'cost': round(float(kitchen.unit_cost(i.pk)), 4)}
                        for i in kitchen.items.values() if i.active],
    }


@api('menu', bump=('menu',), methods=('POST',))
def save_group(request, data):
    """Guarda un grupo de modificadores con todas sus opciones."""
    from apps.core.crud import signed
    group = ModifierGroup.objects.get(pk=data['id'], variety=False) if data.get('id') else ModifierGroup()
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
    if 'products' in data:
        group.products.set(Product.objects.filter(pk__in=[to_int(p, 'Producto') for p in data['products']], combo=None))
    return {'id': group.pk}


PACKS = {'un': ('unidad', 1), 'ml': ('litro', 1000), 'g': ('kg', 1000)}


@api('menu', 'stock', 'stock_ops', bump=('menu', 'stock'))
def varieties(request, data):
    """Insumos intercambiables que se eligen al pedir, como los sabores de una lata. Crea los insumos que falten."""
    if request.method == 'POST':
        need(request.user, 'menu')
        return save_variety(request, data)
    kitchen, rows = Kitchen(), []
    for g in ModifierGroup.objects.filter(variety=True).prefetch_related('options__ingredient', 'recipes__product'):
        options = [{'id': m.pk, 'name': m.name, 'price': m.price, 'paused': m.paused, 'ingredient': m.ingredient_id, 'item': m.ingredient.name, 'stock': m.ingredient.stock,
                    'cost': round(float(kitchen.unit_cost(m.ingredient_id)), 4)} for m in g.options.all()]
        rows.append({'id': g.pk, 'name': g.name, 'unit': g.options.all()[0].ingredient.unit, 'options': options, 'products': [r.product.name for r in g.recipes.all()]})
    return {'rows': rows}


def save_variety(request, data):
    from apps.stock.models import Ingredient, Movement, Warehouse
    from apps.stock.services import move, pending_lines
    group = ModifierGroup.objects.get(pk=data['id'], variety=True) if data.get('id') else ModifierGroup(variety=True)
    group.name, group.min_choices, group.max_choices = to_text(data.get('name'), 'Nombre', 60, True), 1, 1
    rows, unit = data.get('options') or [], data.get('unit') if data.get('unit') in PACKS else 'un'
    names = [to_text(r.get('name'), 'Opción', 60, True) for r in rows]
    if not rows:
        raise ValueError('Agrega al menos una opción.')
    if len({n.lower() for n in names}) < len(names):
        raise ValueError('Hay dos opciones con el mismo nombre.')
    group.save()
    sibling, keep, used = Ingredient.objects.filter(pk__in=group.options.values('ingredient')).first(), [], set()
    for row, name in zip(rows, names):
        mod = group.options.get(pk=row['id']) if row.get('id') else Modifier(group=group)
        if row.get('ingredient'):
            item = Ingredient.objects.get(pk=to_int(row['ingredient'], 'Insumo'))
        else:
            full = f'{name} {group.name[:1].lower()}{group.name[1:]}'[:120]
            item = Ingredient.objects.filter(name__iexact=full).first()
            if not item:
                need(request.user, 'stock')
                pack, size = PACKS[unit]
                item = Ingredient(name=full, unit=unit, pack_name=pack, pack_qty=size, category=sibling.category if sibling else 'beverages' if data.get('drinks', True) else 'other',
                                  warehouse=sibling.warehouse if sibling else Warehouse.objects.first(), taxes=sibling.taxes if sibling else ['iva'],
                                  cost=to_dec(row.get('cost') or 0, 'Costo') / size)
                item.full_clean(exclude=['cost'])
                item.save()
                item.sku = f'INS-{item.pk:04}'
                item.save(update_fields=['sku'])
                if row.get('stock'):
                    move(item, Movement.INITIAL, to_dec(row['stock'], 'Stock'), request.user, note='Stock inicial')
        if item.unit != unit:
            raise ValueError(f'«{item.name}» no se mide igual que el resto. Todas las opciones deben usar la misma unidad.')
        if item.pk in used:
            raise ValueError(f'«{item.name}» está en dos opciones.')
        used.add(item.pk)
        mod.name, mod.price, mod.ingredient, mod.quantity = name, to_int(row.get('price') or 0, 'Precio extra', 0, 10**6), item, 0
        mod.save()
        keep.append(mod.pk)
    gone = {m.pk: m.name for m in group.options.exclude(pk__in=keep)}
    if gone:
        busy = next((gone[m['id']] for line in pending_lines() for m in line.mods if m['id'] in gone), None)
        if busy:
            raise ValueError(f'Hay pedidos en curso con {busy}. Quítala cuando se entreguen.')
        for r in group.recipes.exclude(only=[]).select_related('product'):
            r.only = [pk for pk in r.only if pk not in gone]
            if not r.only:
                raise ValueError(f'{r.product.name} solo usa {", ".join(gone.values())}. Cambia su receta primero.')
            r.save(update_fields=['only'])
        group.options.filter(pk__in=gone).delete()
    if data.get('sell'):  # además se vende sola: un producto cuya receta es una unidad de la variedad
        sell, category = data['sell'], Category.objects.get(pk=data['sell'].get('category'))
        usual = Product.objects.filter(category=category, combo=None).values_list('station', flat=True).first()
        station = Station.objects.filter(pk=usual).first() or Station.objects.filter(area='barra').first() or Station.objects.first()
        p = Product(name=to_text(sell.get('name') or group.name, 'Nombre en la carta', 120, True), price=to_int(sell.get('price'), 'Precio', 1, 10**7), category=category, station=station, cook_minutes=3,
                    course=guess_course(station, category))
        p.full_clean()
        p.save()
        save_recipe(p, [{'group': group.pk, 'quantity': 1 if unit == 'un' else sell.get('quantity')}], False)
    refresh_availability()
    audit(request.user, 'Variedad guardada', f'{group.name}: {", ".join(names)}')
    return {'id': group.pk}


@api('menu', 'kitchen', 'floor', bump=('menu',), methods=('POST',))
def pause_option(request, data, pk):
    """Deja una variedad disponible o no en todo lo que la usa."""
    need(request.user, 'menu', 'kitchen')
    mod = Modifier.objects.select_related('group').get(pk=pk, group__variety=True)
    mod.paused = not data.get('on')
    mod.save(update_fields=['paused'])
    refresh_availability()
    audit(request.user, 'Opción pausada' if mod.paused else 'Opción reactivada', f'{mod.group.name}: {mod.name}')
    return {'paused': mod.paused}


@api('menu', bump=('menu',), methods=('POST',))
def save_combo(request, data):
    """Crea o edita un combo: un producto con precio propio que contiene otros de la carta."""
    combo = Combo.objects.select_related('product').get(product=data['id']) if data.get('id') else None
    wanted = {}
    for row in data.get('items') or []:
        pk = to_int(row.get('product'), 'Producto')
        wanted[pk] = wanted.get(pk, 0) + to_int(row.get('qty'), 'Cantidad', 1, 20)
    parts = Product.objects.select_related('station').in_bulk(wanted)
    if len(parts) != len(wanted) or Combo.objects.filter(product__in=wanted).exists():
        raise ValueError('Un combo solo puede incluir productos de la carta.')
    if sum(wanted.values()) < 2:
        raise ValueError('Agrega al menos dos unidades. Por ejemplo, 2 mojitos.')
    p = combo.product if combo else Product(track_stock=True)
    p.name, p.price = to_text(data.get('name'), 'Nombre', 120, True), to_int(data.get('price'), 'Precio', 1, 10**7)
    p.description, p.category = to_text(data.get('description'), 'Descripción', 400), Category.objects.get(pk=data.get('category'))
    p.station, p.course, p.active = next(iter(parts.values())).station, 0, bool(data.get('active', True))
    if 'i18n' in data:
        p.i18n = data['i18n']
    p.full_clean()
    p.save()
    combo = combo or Combo(product=p)
    combo.days = sorted({to_int(d, 'Día', 0, 6) for d in data.get('days') or []})
    combo.start, combo.end = (to_time(data[k], 'Horario') if data.get(k) else None for k in ('start', 'end'))
    combo.save()
    combo.items.all().delete()
    ComboItem.objects.bulk_create([ComboItem(combo=combo, product=parts[pk], qty=qty) for pk, qty in wanted.items()])
    refresh_availability()
    audit(request.user, 'Combo guardado', f'{p.name} · {p.price}')
    return {'id': p.pk}
