from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.db.models import F

FLOOR, CHARGE, CASH, VOID, KITCHEN, STOCK_OPS, STOCK, MENU, PURCHASING, TEAM, FINANCE, CRM, ADMIN, PRICE = (
    'floor', 'charge', 'cash', 'void', 'kitchen', 'stock_ops', 'stock', 'menu', 'purchasing', 'team',
    'finance', 'crm', 'admin', 'price',
)
ALL = {FLOOR, CHARGE, CASH, VOID, KITCHEN, STOCK_OPS, STOCK, MENU, PURCHASING, TEAM, FINANCE, CRM, ADMIN, PRICE}


class Staff(models.Model):
    ROLES = [
        ('ADMIN', 'Administrador'), ('SUPERVISOR', 'Supervisor'), ('GARZON', 'Garzón'), ('CAJA', 'Caja'),
        ('COCINA', 'Cocina'), ('BARRA', 'Barra'), ('BODEGA', 'Bodega'),
    ]
    EMPLOYMENT = [('full', 'Jornada completa'), ('part', 'Jornada parcial'), ('temp', 'Temporal')]
    GRANTS = {'cash': 'Abrir y cerrar caja', 'price': 'Aprobar descuentos y cortesías', 'void': 'Anulaciones y devoluciones', 'menu': 'Precios y carta', 'finance': 'Reportes financieros', 'purchasing': 'Compras y proveedores', 'stock': 'Administrar bodega'}
    CAPS = {
        'ADMIN': ALL,
        'SUPERVISOR': ALL - {ADMIN, FINANCE},
        'GARZON': {FLOOR, CHARGE},
        'CAJA': {FLOOR, CHARGE, CASH, CRM},
        'COCINA': {KITCHEN, STOCK_OPS},
        'BARRA': {KITCHEN, STOCK_OPS, FLOOR, CHARGE},
        'BODEGA': {STOCK_OPS, STOCK, PURCHASING},
    }
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='staff')
    role = models.CharField(max_length=12, choices=ROLES, default='GARZON')
    pin = models.CharField(max_length=128, blank=True)
    hourly_cost = models.PositiveIntegerField(default=0)
    # Permisos individuales por sobre los del rol: {capacidad: True|False}
    grants = models.JSONField(default=dict, blank=True)
    rut = models.CharField(max_length=12, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=160, blank=True)
    position = models.CharField(max_length=80, blank=True)
    employment = models.CharField(max_length=10, choices=EMPLOYMENT, blank=True)
    hired = models.DateField(null=True, blank=True)
    emergency_name = models.CharField(max_length=100, blank=True)
    emergency_phone = models.CharField(max_length=20, blank=True)

    @property
    def name(self):
        return self.user.get_full_name().strip() or self.user.username

    @property
    def caps(self):
        base = set(self.CAPS.get(self.role, set()))
        for cap, allowed in (self.grants or {}).items():
            if self.role != 'ADMIN' and cap in self.GRANTS:
                base = base | {cap} if allowed else base - {cap}
        return base

    def set_pin(self, raw):
        raw = str(raw or '')
        if not (raw.isdigit() and 4 <= len(raw) <= 6):
            raise ValueError('El PIN debe tener entre 4 y 6 dígitos.')
        self.pin = make_password(raw)

    def check_pin(self, raw):
        return bool(self.pin) and check_password(str(raw or ''), self.pin)

    def __str__(self):
        return self.name


def default_fees():
    # Referenciales: reemplazar por las tasas del contrato en Ajustes.
    return {'debit': 1.5, 'credit': 2.95, 'transfer': 0, 'cash': 0}


class Config(models.Model):
    """Fila única con las reglas del local."""
    CONSUME = [('ready', 'Al marcar listo en cocina'), ('paid', 'Al cobrar')]
    restaurant_name = models.CharField(max_length=80, default='Mi restaurante')
    legal_name = models.CharField(max_length=120, blank=True)
    rut = models.CharField(max_length=12, blank=True)
    address = models.CharField(max_length=160, blank=True)
    welcome = models.CharField(max_length=200, default='Descubre nuestra carta y pide desde tu mesa.')
    public_url = models.URLField(blank=True)
    review_url = models.URLField(blank=True)
    tip_rate = models.PositiveSmallIntegerField(default=10)
    tip_floor_share = models.PositiveSmallIntegerField(default=70)
    points_rate = models.DecimalField(max_digits=4, decimal_places=1, default=3)
    consume_on = models.CharField(max_length=6, choices=CONSUME, default='ready')
    qr_ordering = models.BooleanField(default=True)
    wait_alert = models.PositiveSmallIntegerField(default=15)
    weekly_hours = models.PositiveSmallIntegerField(default=42)
    fees = models.JSONField(default=default_fees)
    shift_hours = models.PositiveSmallIntegerField(default=18)  # desde cuándo recordar que la caja sigue abierta
    # Avisos por tiempo, en minutos
    no_order_alert = models.PositiveSmallIntegerField(default=8)
    counter_alert = models.PositiveSmallIntegerField(default=40)
    booking_notice = models.PositiveSmallIntegerField(default=90)
    kitchen_mid = models.PositiveSmallIntegerField(default=8)
    kitchen_late = models.PositiveSmallIntegerField(default=15)
    bar_mid = models.PositiveSmallIntegerField(default=3)
    bar_late = models.PositiveSmallIntegerField(default=7)
    pickup_alert = models.PositiveSmallIntegerField(default=4)
    rush_count = models.PositiveSmallIntegerField(default=5)
    # Carta pública
    headline = models.CharField(max_length=160, blank=True)
    carta = models.JSONField(default=dict, blank=True)  # aspecto y funciones: ver apps/menu/carta.py
    banner_on = models.BooleanField(default=False)
    banner_title = models.CharField(max_length=120, default='Nuestra recomendación')
    banner_text = models.CharField(max_length=300, blank=True)
    banner_product = models.PositiveIntegerField(null=True, blank=True)
    featured_order = models.JSONField(default=list, blank=True)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Audit(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    action = models.CharField(max_length=60)
    detail = models.CharField(max_length=300, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-id',)


class Pulse(models.Model):
    """Contador por tema. Las pantallas preguntan solo por estos números y recargan únicamente si cambian."""
    topic = models.CharField(max_length=12, primary_key=True)
    n = models.PositiveBigIntegerField(default=0)

    @classmethod
    def bump(cls, *topics):
        for topic in topics:
            if not cls.objects.filter(pk=topic).update(n=F('n') + 1):
                cls.objects.create(topic=topic, n=1)


def audit(user, action, detail=''):
    Audit.objects.create(user=user if getattr(user, 'pk', None) else None, action=action, detail=str(detail)[:300])
