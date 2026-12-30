from django.conf import settings
from django.db import models

from apps.salon.models import CHANNELS, Register
from apps.team.services import business_day

USER = settings.AUTH_USER_MODEL


class CashSession(models.Model):
    register = models.ForeignKey(Register, on_delete=models.PROTECT, related_name='sessions')
    opened_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    closed_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    opening = models.PositiveIntegerField(default=0)
    day = models.DateField(db_index=True, editable=False)  # jornada a la que pertenece, aunque se cierre al día siguiente
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, db_index=True)
    counted = models.PositiveIntegerField(null=True)
    expected = models.IntegerField(null=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ('-id',)
        constraints = [models.UniqueConstraint(fields=('register',), condition=models.Q(closed_at=None), name='one_open_session_per_register')]

    def save(self, *args, **kwargs):
        if not self.register_id:
            self.register = Register.main()
        self.day = self.day or business_day()
        super().save(*args, **kwargs)

    @classmethod
    def current(cls, register):
        return cls.objects.filter(closed_at=None, register=register).select_related('register').first()

    @classmethod
    def open_ids(cls):
        return set(cls.objects.filter(closed_at=None).values_list('register_id', flat=True))


class CashMove(models.Model):
    IN, PETTY, WITHDRAW = 'in', 'petty', 'withdraw'
    KINDS = [(IN, 'Ingreso'), (PETTY, 'Caja chica'), (WITHDRAW, 'Retiro')]
    session = models.ForeignKey(CashSession, on_delete=models.CASCADE, related_name='moves')
    kind = models.CharField(max_length=8, choices=KINDS)
    amount = models.PositiveIntegerField()
    note = models.CharField(max_length=140)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-id',)


class Sale(models.Model):
    """Un cobro. Una orden dividida genera varios."""
    order = models.ForeignKey('salon.Order', on_delete=models.PROTECT, related_name='sales')
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name='sales')
    key = models.CharField(max_length=40, unique=True)
    channel = models.CharField(max_length=10, choices=CHANNELS)
    label = models.CharField(max_length=80)
    subtotal = models.PositiveIntegerField()
    discount = models.PositiveIntegerField(default=0)
    tip = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField()
    guests = models.DecimalField(max_digits=7, decimal_places=3, default=0)
    waiter = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    customer = models.ForeignKey('crm.Customer', null=True, on_delete=models.SET_NULL, related_name='sales')
    coupon = models.ForeignKey('crm.Coupon', null=True, on_delete=models.SET_NULL, related_name='+')
    points_used = models.PositiveIntegerField(default=0)
    points_earned = models.PositiveIntegerField(default=0)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    voided_at = models.DateTimeField(null=True)
    void_reason = models.CharField(max_length=140, blank=True)

    class Meta:
        ordering = ('-id',)

    @property
    def net(self):
        """Venta sin propina y con descuentos (IVA incluido)."""
        return self.subtotal - self.discount


class SaleLine(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='lines')
    line = models.ForeignKey('salon.Line', null=True, on_delete=models.SET_NULL, related_name='+')
    product = models.ForeignKey('menu.Product', null=True, on_delete=models.SET_NULL, related_name='+')
    category = models.CharField(max_length=80)
    name = models.CharField(max_length=120)
    qty = models.DecimalField(max_digits=9, decimal_places=4)
    amount = models.PositiveIntegerField()
    net_amount = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bonus = models.PositiveIntegerField(default=0)
    by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')


class Payment(models.Model):
    METHODS = [('cash', 'Efectivo'), ('debit', 'Débito'), ('credit', 'Crédito'), ('transfer', 'Transferencia')]
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='payments')
    method = models.CharField(max_length=8, choices=METHODS)
    amount = models.PositiveIntegerField()
    fee = models.PositiveIntegerField(default=0)


class Refund(models.Model):
    """Dinero devuelto por un producto ya pagado. El cobro queda rebajado; aquí se guarda qué se devolvió y por qué."""
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='refunds')
    name = models.CharField(max_length=120)
    qty = models.DecimalField(max_digits=9, decimal_places=4)
    amount = models.PositiveIntegerField()  # sin propina
    tip = models.PositiveIntegerField(default=0)
    methods = models.JSONField(default=list)  # [{method, amount}]
    reason = models.CharField(max_length=140)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('id',)


class TipPayout(models.Model):
    session = models.ForeignKey(CashSession, on_delete=models.CASCADE, related_name='tips')
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    name = models.CharField(max_length=120)
    pool = models.CharField(max_length=8, choices=[('floor', 'Salón'), ('back', 'Cocina y barra')])
    amount = models.PositiveIntegerField()
    bonus = models.PositiveIntegerField(default=0)
    paid_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ('pool', 'name')
