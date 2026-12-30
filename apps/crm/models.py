from django.db import models


class Customer(models.Model):
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=20, unique=True)
    email = models.EmailField(blank=True)
    birthday = models.DateField(null=True, blank=True)
    allergies = models.CharField(max_length=160, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    points = models.PositiveIntegerField(default=0, editable=False)
    marketing = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('name',)

    @staticmethod
    def alias(phone):
        return f'Cliente {phone[-4:]}'

    @property
    def nameless(self):
        return self.name == self.alias(self.phone)

    @classmethod
    def by_phone(cls, phone, name=''):
        """Basta el teléfono: si es nuevo se crea, y el nombre se completa cuando se sepa."""
        customer = cls.objects.filter(phone=phone).first()
        if not customer:
            return cls.objects.create(phone=phone, name=name or cls.alias(phone))
        if name and customer.nameless:
            customer.name = name
            customer.save(update_fields=['name'])
        return customer

    def __str__(self):
        return self.name


class PointEntry(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='entries')
    points = models.IntegerField()
    note = models.CharField(max_length=100)
    sale = models.ForeignKey('sales.Sale', null=True, on_delete=models.CASCADE, related_name='entries')
    seat = models.PositiveSmallIntegerField(null=True)  # cuenta separada que los ganó; vacío = la mesa
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-id',)


class Coupon(models.Model):
    KINDS = [('percent', '%'), ('amount', '$')]
    code = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=7, choices=KINDS, default='percent')
    value = models.PositiveIntegerField()
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.CASCADE, related_name='coupons')
    expires = models.DateField(null=True, blank=True)
    max_uses = models.PositiveIntegerField(default=1)
    uses = models.PositiveIntegerField(default=0, editable=False)
    campaign = models.CharField(max_length=60, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-id',)


class Survey(models.Model):
    order = models.ForeignKey('salon.Order', on_delete=models.CASCADE, related_name='surveys')
    seat = models.PositiveSmallIntegerField(null=True)  # una opinión por cuenta; vacío = toda la mesa
    rating = models.PositiveSmallIntegerField()
    service = models.PositiveSmallIntegerField(null=True)  # la atención, aparte de la comida y los tiempos; opcional
    comment = models.CharField(max_length=500, blank=True)
    at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)

    LOW = models.Q(rating__lte=3) | models.Q(service__lte=3)

    class Meta:
        ordering = ('-id',)

    @property
    def low(self):
        return min(self.rating, self.service or 5) <= 3
