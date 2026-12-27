from django.db import models

from .carta import check_i18n, check_tags


class Station(models.Model):
    name = models.CharField(max_length=40, unique=True)
    AREAS = [('cocina', 'Monitor de cocina'), ('barra', 'Monitor de barra')]
    color = models.CharField(max_length=9, default='#2563EB')
    position = models.PositiveSmallIntegerField(default=0)
    area = models.CharField(max_length=6, choices=AREAS, default='cocina')

    class Meta:
        ordering = ('position', 'id')

    def __str__(self):
        return self.name


def on_schedule(days, start, end, now):
    """¿Está `now` dentro de los días y horas indicados? Sin datos, siempre. Acepta horarios que cruzan la medianoche."""
    day, clock = now.weekday(), now.time()
    if start and end and start > end:
        if clock < end:
            day = (day - 1) % 7
        elif clock < start:
            return False
    elif (start and clock < start) or (end and clock >= end):
        return False
    return not days or day in days


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    icon = models.CharField(max_length=20, default='plate')
    color = models.CharField(max_length=9, default='#2563EB')
    position = models.PositiveSmallIntegerField(default=0)
    # Carta digital: pestaña, foto, traducciones y cuándo se muestra
    section = models.CharField(max_length=30, blank=True)
    image = models.FileField(upload_to='categorias/', blank=True)
    i18n = models.JSONField(default=dict, blank=True, validators=[check_i18n])
    visible = models.BooleanField(default=True)
    days = models.JSONField(default=list, blank=True)
    start = models.TimeField(null=True, blank=True)
    end = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ('position', 'name')

    def on_menu(self, now):
        return self.visible and on_schedule(self.days, self.start, self.end, now)

    def __str__(self):
        return self.name


class ModifierGroup(models.Model):
    name = models.CharField(max_length=60)
    min_choices = models.PositiveSmallIntegerField(default=0)
    max_choices = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ('name',)

    def __str__(self):
        return self.name


class Modifier(models.Model):
    """`ingredient` + `quantity` ajusta la receta: positivo agrega, negativo quita."""
    group = models.ForeignKey(ModifierGroup, on_delete=models.CASCADE, related_name='options')
    name = models.CharField(max_length=60)
    price = models.IntegerField(default=0)
    ingredient = models.ForeignKey('stock.Ingredient', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    class Meta:
        ordering = ('id',)


class Product(models.Model):
    COURSES = [(0, 'Bebidas'), (1, 'Entradas'), (2, 'Fondos'), (3, 'Postres')]
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=400, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='products')
    station = models.ForeignKey(Station, on_delete=models.PROTECT, related_name='products')
    price = models.PositiveIntegerField()
    image = models.FileField(upload_to='productos/', blank=True)
    course = models.PositiveSmallIntegerField(choices=COURSES, default=2)
    cook_minutes = models.PositiveSmallIntegerField(default=12)
    allergens = models.CharField(max_length=160, blank=True)
    tags = models.JSONField(default=list, blank=True, validators=[check_tags])
    i18n = models.JSONField(default=dict, blank=True, validators=[check_i18n])
    bonus = models.PositiveIntegerField(default=0)
    featured = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    paused = models.BooleanField(default=False)
    stock_out = models.BooleanField(default=False, editable=False)
    track_stock = models.BooleanField(default=True)
    groups = models.ManyToManyField(ModifierGroup, blank=True, related_name='products')

    class Meta:
        ordering = ('category__position', 'name')

    @property
    def available(self):
        return self.active and not self.paused and not self.stock_out

    def __str__(self):
        return self.name


class Promotion(models.Model):
    PERCENT, TWO, COMBO = 'percent', '2x1', 'combo'
    KINDS = [(PERCENT, '% de descuento'), (TWO, '2x1'), (COMBO, 'Combo a precio fijo')]
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=8, choices=KINDS, default=PERCENT)
    value = models.PositiveIntegerField(default=0)
    days = models.JSONField(default=list, blank=True)
    start = models.TimeField(null=True, blank=True)
    end = models.TimeField(null=True, blank=True)
    channel = models.CharField(max_length=10, blank=True)
    categories = models.ManyToManyField(Category, blank=True, related_name='+')
    products = models.ManyToManyField(Product, blank=True, related_name='+')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ('name',)

    def live(self, now, channel):
        if not self.active or (self.channel and self.channel != channel):
            return False
        return on_schedule(self.days, self.start, self.end, now)


class Picture(models.Model):
    """Imágenes de la carta digital. La portada admite varias; las demás, una."""
    COVER, LOGO, BACK, POPUP = 'portada', 'logo', 'fondo', 'aviso'
    KINDS = [(COVER, 'Portada'), (LOGO, 'Logo'), (BACK, 'Fondo'), (POPUP, 'Aviso')]
    kind = models.CharField(max_length=8, choices=KINDS)
    image = models.FileField(upload_to='carta/')
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('position', 'id')
