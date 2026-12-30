import secrets

from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


def token():
    return secrets.token_urlsafe(16)


CHANNELS = [('salon', 'Salón'), ('barra', 'Barra'), ('evento', 'Evento privado')]


class Register(models.Model):
    """Una caja. Cada tienda del local puede tener la suya, con sus salones y su propia apertura y cierre."""
    name = models.CharField(max_length=60, unique=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ('id',)

    @classmethod
    def main(cls):
        return cls.objects.filter(active=True).first() or cls.objects.create(name='Caja principal')

    def __str__(self):
        return self.name


class Room(models.Model):
    name = models.CharField(max_length=60, unique=True)
    position = models.PositiveSmallIntegerField(default=0)
    channel = models.CharField(max_length=10, choices=CHANNELS, default='salon')
    register = models.ForeignKey(Register, null=True, blank=True, on_delete=models.PROTECT, related_name='rooms')

    class Meta:
        ordering = ('position', 'id')

    def save(self, *args, **kwargs):
        if not self.register_id:
            self.register = Register.main()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Table(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name='tables')
    number = models.CharField(max_length=10)
    shape = models.CharField(max_length=6, choices=[('square', 'Rectangular'), ('circle', 'Redonda')], default='square')
    x = models.PositiveSmallIntegerField(default=40)
    y = models.PositiveSmallIntegerField(default=40)
    w = models.PositiveSmallIntegerField(default=130)
    h = models.PositiveSmallIntegerField(default=110)
    seats = models.PositiveSmallIntegerField(default=4)
    cleaning = models.BooleanField(default=False)
    token = models.CharField(max_length=32, default=token, unique=True)

    class Meta:
        ordering = ('room__position', 'id')
        constraints = [models.UniqueConstraint(fields=('room', 'number'), name='table_number_in_room')]


class Order(models.Model):
    """Todo el consumo de una visita o pedido, desde que se abre hasta que queda pagado."""
    OPEN, BILL, CLOSED, VOID = 'open', 'bill', 'closed', 'void'
    STATUS = [(OPEN, 'Abierta'), (BILL, 'Esperando cuenta'), (CLOSED, 'Cerrada'), (VOID, 'Anulada')]
    LIVE = (OPEN, BILL)
    table = models.ForeignKey(Table, null=True, on_delete=models.SET_NULL, related_name='orders')
    register = models.ForeignKey(Register, null=True, on_delete=models.PROTECT, related_name='orders')
    label = models.CharField(max_length=80, blank=True)
    channel = models.CharField(max_length=10, choices=CHANNELS, default='salon')
    status = models.CharField(max_length=6, choices=STATUS, default=OPEN, db_index=True)
    guests = models.PositiveSmallIntegerField(default=1)
    waiter = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    customer = models.ForeignKey('crm.Customer', null=True, on_delete=models.SET_NULL, related_name='orders')
    token = models.CharField(max_length=32, default=token, unique=True)
    call = models.CharField(max_length=80, blank=True)
    call_at = models.DateTimeField(null=True)
    accounts = models.JSONField(default=list, blank=True)  # cuentas separadas: [{n, name, pax}]; Line.seat guarda n
    discount_pct = models.PositiveSmallIntegerField(default=0)
    redeem = models.BooleanField(default=False, db_default=False)  # el cliente pidió pagar con sus puntos
    opened_at = models.DateTimeField(auto_now_add=True, db_index=True)
    bill_at = models.DateTimeField(null=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ('id',)
        constraints = [models.UniqueConstraint(
            fields=('table',), condition=models.Q(status__in=('open', 'bill')), name='one_live_order_per_table',
        )]

    def save(self, *args, **kwargs):
        if not self.register_id:  # toda cuenta pertenece a una caja: ahí se cobra
            self.register = (self.table.room.register if self.table_id else None) or Register.main()
        super().save(*args, **kwargs)

    @property
    def title(self):
        return f'Mesa {self.table.number}' if self.table_id else (self.label or f'Pedido {self.pk}')


class Member(models.Model):
    """Cliente de una cuenta separada. El de la mesa completa va en Order.customer."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='members')
    seat = models.PositiveSmallIntegerField()
    customer = models.ForeignKey('crm.Customer', on_delete=models.CASCADE, related_name='+')
    redeem = models.BooleanField(default=False)

    class Meta:
        ordering = ('seat',)
        constraints = [models.UniqueConstraint(fields=('order', 'seat'), name='one_member_per_account')]


class Ticket(models.Model):
    """Un envío a cocina. Si viene por tiempos, `fired_at` queda vacío hasta que el garzón lo marcha."""
    LATER = 9  # unidades de un combo que el cliente pedirá después: se envían de a una
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='tickets')
    course = models.PositiveSmallIntegerField(default=0)
    key = models.CharField(max_length=40, db_index=True)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    fired_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ('id',)


class Line(models.Model):
    REQUESTED, SENT, COOKING, READY, SERVED, VOID = 'requested', 'sent', 'cooking', 'ready', 'served', 'void'
    STATUS = [(REQUESTED, 'Pedido por cliente'), (SENT, 'En espera'), (COOKING, 'En preparación'),
              (READY, 'Listo'), (SERVED, 'Entregado'), (VOID, 'Anulado')]
    PENDING = (SENT, COOKING, READY)  # comandado y aún sin entregar
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='lines')
    ticket = models.ForeignKey(Ticket, null=True, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey('menu.Product', on_delete=models.PROTECT, related_name='+')
    station = models.ForeignKey('menu.Station', on_delete=models.PROTECT, related_name='+')
    promo = models.ForeignKey('menu.Promotion', null=True, on_delete=models.SET_NULL, related_name='+')
    combo = models.ForeignKey('menu.Product', null=True, on_delete=models.PROTECT, related_name='+')  # combo del que forma parte
    combo_key = models.CharField(max_length=32, blank=True, default='', db_default='')  # une las unidades de un mismo combo
    name = models.CharField(max_length=120)
    qty = models.PositiveSmallIntegerField(default=1)
    price = models.PositiveIntegerField()
    base_price = models.PositiveIntegerField(null=True)  # precio de carta, si se autorizó uno menor
    mods = models.JSONField(default=list)
    note = models.CharField(max_length=140, blank=True)
    seat = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=9, choices=STATUS, default=SENT, db_index=True)
    paid_qty = models.DecimalField(max_digits=9, decimal_places=4, default=0)
    paid = models.PositiveIntegerField(default=0)
    consumed = models.BooleanField(default=False)
    by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    ready_at = models.DateTimeField(null=True)
    served_at = models.DateTimeField(null=True)
    void_at = models.DateTimeField(null=True)
    void_reason = models.CharField(max_length=140, blank=True)
    void_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    void_seen = models.BooleanField(default=False, db_default=False)  # cocina o barra ya se enteró
    returned = models.BooleanField(default=False, db_default=False)  # se entregó y el cliente lo devolvió: queda anulado
    remake = models.CharField(max_length=140, blank=True, default='', db_default='')  # repone una devolución; guarda el motivo
    fix = models.BooleanField(default=False, db_default=False)  # es el mismo producto, que volvió para un arreglo: `remake` dice cuál

    class Meta:
        ordering = ('id',)


class PriceRequest(models.Model):
    """Cortesía o descuento. Un garzón nunca cambia un precio por su cuenta: lo pide, y alguien con permiso lo aplica o lo autoriza a hacerlo una vez."""
    PENDING, APPLIED, REJECTED, GRANTED, CANCELLED = 'pending', 'applied', 'rejected', 'granted', 'cancelled'
    STATUS = [(PENDING, 'Por revisar'), (APPLIED, 'Aplicado'), (REJECTED, 'Rechazado'), (GRANTED, 'Con permiso para editar'), (CANCELLED, 'Sin efecto')]
    KINDS = [('free', 'Cortesía'), ('pct', 'Descuento'), ('price', 'Precio especial')]
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='price_requests')
    items = models.JSONField(default=list)  # [{line, qty, name, price}]; vacío es toda la cuenta
    kind = models.CharField(max_length=5, choices=KINDS)
    value = models.PositiveIntegerField(default=0)
    reason = models.CharField(max_length=140)
    status = models.CharField(max_length=9, choices=STATUS, default=PENDING, db_index=True)
    amount = models.PositiveIntegerField(default=0)  # cuánto se dejó de cobrar al aplicarlo
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    decided_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    reply = models.CharField(max_length=140, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ('-id',)


class Booking(models.Model):
    """Reserva. No tiene duración: ocupa su mesa desde que llegan hasta que la cuenta se cierra."""
    BOOKED, SEATED, NOSHOW, CANCELLED, DONE = 'booked', 'seated', 'noshow', 'cancelled', 'done'
    STATUS = [(BOOKED, 'Por llegar'), (SEATED, 'En mesa'), (NOSHOW, 'No llegó'), (CANCELLED, 'Cancelada'), (DONE, 'Terminada')]
    ACTIVE = (BOOKED, SEATED)
    SOURCES = [('whatsapp', 'WhatsApp'), ('instagram', 'Instagram'), ('phone', 'Teléfono'), ('local', 'En el local'), ('other', 'Otro')]
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=20, blank=True)
    party = models.PositiveSmallIntegerField(default=2)
    at = models.DateTimeField(db_index=True)
    source = models.CharField(max_length=10, choices=SOURCES, blank=True, default='')
    table = models.ForeignKey(Table, null=True, blank=True, on_delete=models.SET_NULL, related_name='bookings')
    status = models.CharField(max_length=9, choices=STATUS, default=BOOKED)
    note = models.CharField(max_length=160, blank=True)
    arrived = models.PositiveSmallIntegerField(default=0)  # personas que ya llegaron
    arrived_at = models.DateTimeField(null=True)
    seated_at = models.DateTimeField(null=True)
    order = models.ForeignKey(Order, null=True, on_delete=models.SET_NULL, related_name='bookings')
    reason = models.CharField(max_length=140, blank=True)  # por qué se canceló
    by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True, null=True)
    customer = models.ForeignKey('crm.Customer', null=True, on_delete=models.SET_NULL, related_name='bookings')

    class Meta:
        ordering = ('at', 'id')
