from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


def default_taxes():
    return ['iva']


class Warehouse(models.Model):
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ('id',)

    def __str__(self):
        return self.name


class Ingredient(models.Model):
    """Insumo comprado o preparación propia (`is_prep`). El stock siempre está en la unidad base."""
    UNITS = [('g', 'gramos'), ('ml', 'mililitros'), ('un', 'unidades')]
    CATEGORIES = [('beverages', 'Bebidas'), ('spirits', 'Destilados y licores'), ('beer', 'Cervezas'), ('wines', 'Vinos'), ('dairy', 'Lácteos'), ('meat', 'Carnes y aves'),
                  ('produce', 'Frutas y verduras'), ('pantry', 'Despensa'), ('other', 'Otros')]
    name = models.CharField(max_length=120, unique=True)
    sku = models.CharField(max_length=80, blank=True)
    category = models.CharField(max_length=10, choices=CATEGORIES, default='other')
    taxes = models.JSONField(default=default_taxes, blank=True)  # claves de purchasing.taxes
    unit = models.CharField(max_length=2, choices=UNITS, default='g')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='ingredients')
    stock = models.DecimalField(max_digits=14, decimal_places=3, default=0, editable=False)
    min_stock = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    pack_name = models.CharField(max_length=40, default='kg')
    pack_qty = models.DecimalField(max_digits=12, decimal_places=3, default=1000)
    supplier = models.ForeignKey('purchasing.Supplier', null=True, blank=True, on_delete=models.SET_NULL, related_name='ingredients')
    is_prep = models.BooleanField(default=False)
    yield_qty = models.DecimalField(max_digits=12, decimal_places=3, default=1000)
    shelf_days = models.PositiveSmallIntegerField(default=3)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ('name',)

    def __str__(self):
        return self.name


class RecipeLine(models.Model):
    """Línea de receta de un producto o de una preparación (exactamente uno de los dos).

    Usa un insumo fijo o, solo en productos, una variedad (`group`): qué insumo se descuenta se elige al pedir. `only` limita las opciones; vacío, todas.
    """
    product = models.ForeignKey('menu.Product', null=True, on_delete=models.CASCADE, related_name='recipe')
    prep = models.ForeignKey(Ingredient, null=True, on_delete=models.CASCADE, related_name='recipe')
    ingredient = models.ForeignKey(Ingredient, null=True, on_delete=models.PROTECT, related_name='used_in')
    group = models.ForeignKey('menu.ModifierGroup', null=True, on_delete=models.PROTECT, related_name='recipes')
    only = models.JSONField(default=list, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    waste_pct = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('id',)
        constraints = [models.CheckConstraint(
            condition=models.Q(product__isnull=False, prep__isnull=True) | models.Q(product__isnull=True, prep__isnull=False),
            name='recipe_one_owner',
        ), models.CheckConstraint(
            condition=models.Q(ingredient__isnull=False, group__isnull=True) | models.Q(ingredient__isnull=True, group__isnull=False, prep__isnull=True),
            name='recipe_one_source',
        )]


class Lot(models.Model):
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='lots')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    expires = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=80, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=('ingredient', 'expires'))]


class Movement(models.Model):
    SALE, BUY, WASTE, COUNT, PRODUCE, INITIAL = 'sale', 'buy', 'waste', 'count', 'produce', 'initial'
    KINDS = [(SALE, 'Consumo'), (BUY, 'Compra'), (WASTE, 'Merma'), (COUNT, 'Ajuste de conteo'),
             (PRODUCE, 'Producción'), (INITIAL, 'Stock inicial')]
    REASONS = [('expired', 'Caducidad'), ('cooking', 'Error de cocción'), ('broken', 'Rotura'),
               ('staff', 'Consumo de personal'), ('void', 'Plato anulado'), ('return', 'Devolución de cliente'), ('other', 'Otro')]
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='movements')
    kind = models.CharField(max_length=8, choices=KINDS)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    reason = models.CharField(max_length=10, choices=REASONS, blank=True)
    note = models.CharField(max_length=160, blank=True)
    responsible = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    line = models.ForeignKey('salon.Line', null=True, on_delete=models.SET_NULL, related_name='movements')
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-id',)
        indexes = [models.Index(fields=('kind', 'at')), models.Index(fields=('ingredient', 'at'))]


class Count(models.Model):
    warehouse = models.ForeignKey(Warehouse, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    closed = models.DateTimeField(null=True)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ('-id',)


class CountLine(models.Model):
    count = models.ForeignKey(Count, on_delete=models.CASCADE, related_name='lines')
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='+')
    expected = models.DecimalField(max_digits=14, decimal_places=3, null=True)
    counted = models.DecimalField(max_digits=14, decimal_places=3, null=True)

    class Meta:
        ordering = ('ingredient__name',)
        unique_together = [('count', 'ingredient')]


class Production(models.Model):
    prep = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='productions')
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    due = models.DateField()
    done_at = models.DateTimeField(null=True)
    expires = models.DateField(null=True)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ('due', 'id')
