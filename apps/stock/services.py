from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import F
from django.utils import timezone

from apps.core.models import Config, Pulse
from apps.menu.models import ComboItem, Modifier, ModifierGroup, Product

from .models import Ingredient, Lot, Movement, RecipeLine

ZERO, MILLI = Decimal(0), Decimal('0.001')


class Kitchen:
    """Recetas cargadas en memoria para calcular costo, consumo y disponibilidad sin consultas repetidas."""

    def __init__(self):
        self.items = {i.pk: i for i in Ingredient.objects.all()}
        self.products, self.preps = defaultdict(list), defaultdict(list)
        for row in RecipeLine.objects.all():
            (self.products[row.product_id] if row.product_id else self.preps[row.prep_id]).append(row)
        self.combos = defaultdict(list)  # combo: [(producto, cantidad)]
        for combo, product, qty in ComboItem.objects.values_list('combo__product', 'product', 'qty'):
            self.combos[combo].append((product, qty))
        self.varieties = defaultdict(list)  # variedad: opciones, cada una con su insumo
        for mod in Modifier.objects.filter(group__variety=True, ingredient__isnull=False):
            self.varieties[mod.group_id].append(mod)
        self._cost = {}

    @staticmethod
    def gross(row):
        """Cantidad a retirar de bodega para obtener la cantidad neta de receta."""
        return row.quantity * (100 + row.waste_pct) / 100

    def unit_cost(self, pk, trail=()):
        if pk in self._cost:
            return self._cost[pk]
        item = self.items[pk]
        rows = self.preps.get(pk)
        if item.is_prep and rows and pk not in trail:
            total = sum((self.gross(r) * self.unit_cost(r.ingredient_id, (*trail, pk)) for r in rows), ZERO)
            cost = total / (item.yield_qty or 1)
        else:
            cost = item.cost
        self._cost[pk] = cost
        return cost

    def choices(self, row):
        return [m for m in self.varieties[row.group_id] if not row.only or m.pk in row.only]

    def source(self, row, chosen):
        """Insumo que usa una línea de receta según lo elegido al pedir. None si es una variedad sin elegir."""
        return row.ingredient_id or next((m.ingredient_id for m in self.choices(row) if m.pk in chosen), None)

    def product_cost(self, pk, chosen=()):
        """Costo por porción. Mientras no se elige la variedad, se considera la más cara."""
        if pk in self.combos:
            return sum((self.product_cost(p) * qty for p, qty in self.combos[pk]), ZERO)
        total = ZERO
        for r in self.products.get(pk, []):
            source = self.source(r, chosen)
            total += self.gross(r) * (self.unit_cost(source) if source else max((self.unit_cost(m.ingredient_id) for m in self.choices(r)), default=ZERO))
        return total

    def missing_cost(self, pk):
        """True si algún insumo base de la receta no tiene costo."""
        if pk in self.combos:
            return any(self.missing_cost(p) for p, _ in self.combos[pk])
        def bare(ingredient, depth=0):
            rows = self.preps.get(ingredient)
            if self.items[ingredient].is_prep and rows and depth < 8:
                return any(bare(r.ingredient_id, depth + 1) for r in rows)
            return self.items[ingredient].cost <= 0
        return any(bare(i) for r in self.products.get(pk, []) for i in ([r.ingredient_id] if r.ingredient_id else [m.ingredient_id for m in self.choices(r)]))

    def draw(self, pk, quantity, stock, out, depth=0):
        """Usa primero la preparación lista; lo que falte lo descompone en sus insumos base."""
        rows = self.preps.get(pk)
        item = self.items[pk]
        if item.is_prep and rows and depth < 8:
            ready = min(quantity, max(stock[pk], ZERO))
            if ready:
                stock[pk] -= ready
                out[pk] += ready
            rest = quantity - ready
            if rest > 0:
                for row in rows:
                    self.draw(row.ingredient_id, self.gross(row) * rest / (item.yield_qty or 1), stock, out, depth + 1)
        else:
            stock[pk] -= quantity
            out[pk] += quantity

    def stock(self):
        return {pk: item.stock for pk, item in self.items.items()}

    def needs(self, product_id, qty, mods, stock):
        out = defaultdict(lambda: ZERO)
        extra = defaultdict(lambda: ZERO)
        for mod in mods:
            if mod.ingredient_id and mod.group_id not in self.varieties:
                extra[mod.ingredient_id] += mod.quantity
        chosen = {m.pk for m in mods}
        for row in self.products.get(product_id, []):
            pk, amount = self.source(row, chosen), self.gross(row)
            if not pk:
                continue
            amount += extra.pop(pk, ZERO)
            if amount > 0:
                self.draw(pk, amount * qty, stock, out)
        for pk, amount in extra.items():
            if amount > 0:
                self.draw(pk, amount * qty, stock, out)
        return out

    def short(self, needs, stock):
        return [self.items[pk].name for pk in needs if stock[pk] < 0]

    def fits(self, mod, amount, stock):
        trial, out = dict(stock), defaultdict(lambda: ZERO)
        self.draw(mod.ingredient_id, amount, trial, out)
        return not self.short(out, trial)

    def pick(self, product_id, stock):
        """Por cada variedad de la receta, la opción activa con más existencias. None si alguna no tiene opciones."""
        out = []
        for row in self.products.get(product_id, []):
            if not row.group_id:
                continue
            open_ = sorted((m for m in self.choices(row) if not m.paused), key=lambda m: -stock[m.ingredient_id])
            if not open_:
                return None
            out.append(next((m for m in open_ if self.fits(m, self.gross(row), stock)), open_[0]))
        return out

    def options_out(self, product, stock):
        """Opciones de sus variedades que hoy no se pueden pedir."""
        return [m.pk for row in self.products.get(product.pk, []) if row.group_id for m in self.choices(row)
                if m.paused or product.track_stock and not self.fits(m, self.gross(row), stock)]


def pending_lines():
    from apps.salon.models import Line, Order
    return Line.objects.filter(consumed=False).exclude(status__in=(Line.VOID, Line.REQUESTED)).exclude(order__status=Order.VOID)


def modifiers_for(lines):
    ids = {m['id'] for line in lines for m in line.mods}
    found = Modifier.objects.in_bulk(ids) if ids else {}
    return lambda line: [found[m['id']] for m in line.mods if m['id'] in found]


def free_stock(kitchen):
    """Stock teórico menos lo ya comprometido en comandas en curso."""
    stock = kitchen.stock()
    lines = list(pending_lines())
    mods = modifiers_for(lines)
    for line in lines:
        kitchen.needs(line.product_id, line.qty, mods(line), stock)
    return stock


def ensure_available(entries):
    """`entries`: [(producto, cantidad, modificadores)]. Falla antes de enviar algo que no se puede preparar."""
    kitchen = Kitchen()
    stock = free_stock(kitchen)
    for product, qty, mods in entries:
        if not product.available:
            raise ValueError(f'«{product.name}» está agotado.')
        off = next((m.name for m in mods if m.paused), None)
        if off:
            raise ValueError(f'{product.name}: no queda {off}. Elige otra opción.')
        missing = kitchen.short(kitchen.needs(product.pk, qty, mods, stock), stock)
        if missing and product.track_stock:
            raise ValueError(f'No alcanza el stock para {qty} × {product.name} (falta {", ".join(missing[:3])}).')


def refresh_availability():
    """Desactiva o reactiva productos según stock. Solo avisa a las pantallas si algo cambió."""
    kitchen = Kitchen()
    stock = free_stock(kitchen)
    out, back, changed = [], [], False
    rows = {p.pk: p for p in Product.objects.only('id', 'active', 'paused', 'stock_out', 'track_stock', 'options_out')}
    for product in rows.values():
        if not product.active:
            continue
        trial, empty = dict(stock), False
        # Un combo está disponible si alcanza para todo lo que incluye.
        for pk, qty in kitchen.combos.get(product.pk) or [(product.pk, 1)]:
            part = rows[pk]
            empty = empty or pk != product.pk and (not part.active or part.paused)
            varied = any(r.group_id for r in kitchen.products.get(pk, []))
            for _ in range(qty if varied else 1):  # cada unidad puede llevar una variedad distinta
                mods = kitchen.pick(pk, trial)
                empty = empty or mods is None or part.track_stock and bool(kitchen.short(kitchen.needs(pk, 1 if varied else qty, mods, trial), trial))
        off = [] if product.pk in kitchen.combos else kitchen.options_out(product, stock)
        if off != product.options_out:
            changed = True
            Product.objects.filter(pk=product.pk).update(options_out=off)
        if empty != product.stock_out:
            (out if empty else back).append(product.pk)
    if out:
        Product.objects.filter(pk__in=out).update(stock_out=True)
    if back:
        Product.objects.filter(pk__in=back).update(stock_out=False)
    if out or back or changed:
        Pulse.bump('menu')


def move(ingredient, kind, quantity, user=None, *, cost=None, expires=None, reason='', note='', responsible=None, line=None):
    """Único punto que altera stock. Las salidas consumen lotes por vencimiento (FEFO)."""
    quantity = Decimal(quantity).quantize(MILLI)
    if not quantity:
        return None
    if quantity > 0:
        Lot.objects.create(ingredient=ingredient, quantity=quantity, expires=expires, source=note[:80])
    else:
        left = -quantity
        for lot in ingredient.lots.filter(quantity__gt=0).order_by(F('expires').asc(nulls_last=True), 'id'):
            used = min(lot.quantity, left)
            lot.quantity -= used
            lot.save(update_fields=['quantity'])
            left -= used
            if left <= 0:
                break
    Ingredient.objects.filter(pk=ingredient.pk).update(stock=F('stock') + quantity)
    ingredient.stock += quantity
    return Movement.objects.create(
        ingredient=ingredient, kind=kind, quantity=quantity, unit_cost=ingredient.cost if cost is None else cost,
        reason=reason, note=note[:160], responsible=responsible, line=line, user=user if getattr(user, 'pk', None) else None,
    )


def consume(lines, user=None):
    """Descuenta de bodega los gramos o mililitros exactos de cada línea, una sola vez."""
    lines = [line for line in lines if not line.consumed]
    if not lines:
        return
    kitchen = Kitchen()
    stock = kitchen.stock()
    mods = modifiers_for(lines)
    for line in lines:
        for pk, quantity in kitchen.needs(line.product_id, line.qty, mods(line), stock).items():
            move(kitchen.items[pk], Movement.SALE, -quantity, user, cost=kitchen.unit_cost(pk), note=line.name, line=line)
        line.consumed = True
        line.save(update_fields=['consumed'])
    Pulse.bump('stock')
    refresh_availability()


def restock(ingredient, quantity, unit_price, user, *, expires=None, note=''):
    """Ingreso de compra con costo promedio ponderado."""
    held = max(ingredient.stock, ZERO)
    ingredient.cost = (held * ingredient.cost + quantity * unit_price) / (held + quantity)
    ingredient.save(update_fields=['cost'])
    move(ingredient, Movement.BUY, quantity, user, cost=unit_price, expires=expires, note=note)


def produce(production, quantity, user):
    prep = production.prep
    kitchen = Kitchen()
    rows = kitchen.preps.get(prep.pk)
    if not rows:
        raise ValueError(f'«{prep.name}» no tiene receta. Agrégala antes de producir.')
    stock, needs = kitchen.stock(), defaultdict(lambda: ZERO)
    for row in rows:
        kitchen.draw(row.ingredient_id, kitchen.gross(row) * quantity / prep.yield_qty, stock, needs)
    missing = kitchen.short(needs, stock)
    if missing:
        raise ValueError(f'No alcanza el stock de {", ".join(missing[:4])}.')
    for pk, amount in needs.items():
        move(kitchen.items[pk], Movement.PRODUCE, -amount, user, cost=kitchen.unit_cost(pk), note=f'Para {prep.name}')
    production.quantity, production.done_at, production.user = quantity, timezone.now(), user
    production.expires = timezone.localdate() + timedelta(days=prep.shelf_days)
    production.save()
    move(prep, Movement.PRODUCE, quantity, user, cost=kitchen.unit_cost(prep.pk), expires=production.expires, note='Producción interna')
    refresh_availability()


def save_recipe(owner, rows, is_prep):
    from apps.core.http import to_dec, to_int
    clean, seen = [], set()
    varieties = {} if is_prep else {g.pk: {m.pk for m in g.options.all()} for g in ModifierGroup.objects.filter(variety=True).prefetch_related('options')}
    for row in rows:
        amounts = {'quantity': to_dec(row.get('quantity'), 'Cantidad', positive=True), 'waste_pct': to_int(row.get('waste_pct') or 0, 'Merma', 0, 300)}
        if row.get('group'):
            pk = to_int(row['group'], 'Variedad')
            if pk not in varieties:
                raise ValueError('Una preparación usa insumos fijos: la variedad se elige al vender.' if is_prep else 'Esa variedad ya no existe.')
            if f'v{pk}' in seen:
                raise ValueError('Hay una variedad repetida en la receta.')
            seen.add(f'v{pk}')
            only = {to_int(m, 'Opción') for m in row.get('only') or []}
            if only - varieties[pk]:
                raise ValueError('Una de las opciones elegidas ya no existe. Vuelve a abrir la receta.')
            clean.append(RecipeLine(product=owner, group_id=pk, only=[] if only == varieties[pk] else sorted(only), **amounts))
            continue
        pk = to_int(row.get('ingredient'), 'Insumo')
        if pk in seen:
            raise ValueError('Hay un insumo repetido en la receta.')
        seen.add(pk)
        clean.append(RecipeLine(
            **{'prep' if is_prep else 'product': owner}, ingredient=Ingredient.objects.get(pk=pk), **amounts))
    owner.recipe.all().delete()
    RecipeLine.objects.bulk_create(clean)
    if is_prep and _reaches(owner.pk, owner.pk):
        raise ValueError('La receta se incluye a sí misma. Revisa sus preparaciones.')
    refresh_availability()


def _reaches(start, target):
    graph = defaultdict(set)
    for prep, child in RecipeLine.objects.filter(prep__isnull=False).values_list('prep_id', 'ingredient_id'):
        graph[prep].add(child)
    todo, seen = list(graph[start]), set()
    while todo:
        node = todo.pop()
        if node == target:
            return True
        if node not in seen:
            seen.add(node)
            todo += graph[node]
    return False


def consume_mode():
    return Config.get().consume_on
