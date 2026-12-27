from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import F
from django.utils import timezone

from apps.core.models import Config, Pulse
from apps.menu.models import Modifier, Product

from .models import Ingredient, Lot, Movement, RecipeLine

ZERO, MILLI = Decimal(0), Decimal('0.001')


class Kitchen:
    """Recetas cargadas en memoria para calcular costo, consumo y disponibilidad sin consultas repetidas."""

    def __init__(self):
        self.items = {i.pk: i for i in Ingredient.objects.all()}
        self.products, self.preps = defaultdict(list), defaultdict(list)
        for row in RecipeLine.objects.all():
            (self.products[row.product_id] if row.product_id else self.preps[row.prep_id]).append(row)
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

    def product_cost(self, pk):
        return sum((self.gross(r) * self.unit_cost(r.ingredient_id) for r in self.products.get(pk, [])), ZERO)

    def missing_cost(self, pk):
        """True si algún insumo base de la receta no tiene costo."""
        def bare(ingredient, depth=0):
            rows = self.preps.get(ingredient)
            if self.items[ingredient].is_prep and rows and depth < 8:
                return any(bare(r.ingredient_id, depth + 1) for r in rows)
            return self.items[ingredient].cost <= 0
        return any(bare(r.ingredient_id) for r in self.products.get(pk, []))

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
            if mod.ingredient_id:
                extra[mod.ingredient_id] += mod.quantity
        rows = [(r.ingredient_id, self.gross(r)) for r in self.products.get(product_id, [])]
        for pk, amount in rows:
            amount += extra.pop(pk, ZERO)
            if amount > 0:
                self.draw(pk, amount * qty, stock, out)
        for pk, amount in extra.items():
            if amount > 0:
                self.draw(pk, amount * qty, stock, out)
        return out

    def short(self, needs, stock):
        return [self.items[pk].name for pk in needs if stock[pk] < 0]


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
        missing = kitchen.short(kitchen.needs(product.pk, qty, mods, stock), stock)
        if missing and product.track_stock:
            raise ValueError(f'No alcanza el stock para {qty} × {product.name} (falta {", ".join(missing[:3])}).')


def refresh_availability():
    """Desactiva o reactiva productos según stock. Solo avisa a las pantallas si algo cambió."""
    kitchen = Kitchen()
    stock = free_stock(kitchen)
    out, back = [], []
    for product in Product.objects.filter(active=True).only('id', 'stock_out', 'track_stock'):
        trial = dict(stock)
        empty = product.track_stock and bool(kitchen.short(kitchen.needs(product.pk, 1, [], trial), trial))
        if empty != product.stock_out:
            (out if empty else back).append(product.pk)
    if out:
        Product.objects.filter(pk__in=out).update(stock_out=True)
    if back:
        Product.objects.filter(pk__in=back).update(stock_out=False)
    if out or back:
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
    for row in rows:
        pk = to_int(row.get('ingredient'), 'Insumo')
        if pk in seen:
            raise ValueError('Hay un insumo repetido en la receta.')
        seen.add(pk)
        clean.append(RecipeLine(
            **{'prep' if is_prep else 'product': owner}, ingredient=Ingredient.objects.get(pk=pk),
            quantity=to_dec(row.get('quantity'), 'Cantidad', positive=True), waste_pct=to_int(row.get('waste_pct') or 0, 'Merma', 0, 300),
        ))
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
