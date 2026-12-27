from django.conf import settings
from django.db import models
from django.core.files.storage import FileSystemStorage
from django.utils import timezone

USER = settings.AUTH_USER_MODEL


def private_storage():
    return FileSystemStorage(location=settings.BASE_DIR / 'privado')


PAY_METHODS = [('transfer', 'Transferencia'), ('cash', 'Efectivo'), ('card', 'Tarjeta'), ('check', 'Cheque'), ('credit', 'Crédito del proveedor')]


class Supplier(models.Model):
    name = models.CharField(max_length=120, unique=True)
    rut = models.CharField(max_length=12, blank=True)
    contact = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    lead_days = models.PositiveSmallIntegerField(default=2)
    terms_days = models.PositiveSmallIntegerField(default=30)
    active = models.BooleanField(default=True)
    address = models.CharField(max_length=160, blank=True)
    bank = models.CharField(max_length=80, blank=True)
    account_type = models.CharField(max_length=30, blank=True)
    account_number = models.CharField(max_length=40, blank=True)
    account_email = models.CharField(max_length=100, blank=True)
    pay_method = models.CharField(max_length=10, choices=PAY_METHODS, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    items = models.ManyToManyField('stock.Ingredient', blank=True, related_name='sellers')

    class Meta:
        ordering = ('name',)

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    STATUS = [('draft', 'Por aprobar'), ('approved', 'Aprobada'), ('sent', 'Solicitada'), ('received', 'Recibida, por revisar'), ('reviewed', 'Completada'), ('cancelled', 'Cancelada')]
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='orders')
    status = models.CharField(max_length=9, choices=STATUS, default='draft')
    created = models.DateTimeField(auto_now_add=True)
    expected = models.DateField(null=True)
    received_at = models.DateTimeField(null=True)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    approved_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    receiver = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    reviewer = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    approved_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)
    reviewed_at = models.DateTimeField(null=True)
    review_note = models.CharField(max_length=240, blank=True)
    notes = models.CharField(max_length=400, blank=True)

    class Meta:
        ordering = ('-id',)


class PurchaseLine(models.Model):
    """Cantidades y precios netos por formato de compra (kg, caja, botella…)."""
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    ingredient = models.ForeignKey('stock.Ingredient', on_delete=models.PROTECT, related_name='+')
    packs = models.DecimalField(max_digits=10, decimal_places=3)
    pack_name = models.CharField(max_length=40)
    pack_qty = models.DecimalField(max_digits=12, decimal_places=3)
    price = models.PositiveIntegerField(default=0)
    received = models.DecimalField(max_digits=10, decimal_places=3, null=True)
    expires = models.DateField(null=True)

    class Meta:
        ordering = ('id',)


class PricePoint(models.Model):
    ingredient = models.ForeignKey('stock.Ingredient', on_delete=models.CASCADE, related_name='prices')
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name='prices')
    unit_price = models.DecimalField(max_digits=14, decimal_places=4)
    at = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ('-at', '-id')


class Bill(models.Model):
    """Cuenta por pagar: factura de proveedor, arriendo, servicios básicos, etc."""
    KINDS = [('food', 'Insumos'), ('rent', 'Arriendo'), ('utilities', 'Servicios básicos'), ('payroll', 'Remuneraciones'),
             ('marketing', 'Marketing'), ('maintenance', 'Mantención'), ('taxes', 'Impuestos'), ('other', 'Otros')]
    CENTERS = [('', 'General'), ('salon', 'Salón'), ('barra', 'Barra'), ('evento', 'Eventos privados')]
    DOC_TYPES = [('factura', 'Factura'), ('exenta', 'Factura exenta'), ('boleta', 'Boleta'), ('guia', 'Guía de despacho'), ('otro', 'Otro documento')]
    kind = models.CharField(max_length=12, choices=KINDS, default='food')
    center = models.CharField(max_length=10, choices=CENTERS, blank=True)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT, related_name='bills')
    order = models.ForeignKey(PurchaseOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name='bills')
    description = models.CharField(max_length=140, blank=True)
    number = models.CharField(max_length=30, blank=True)
    date = models.DateField(default=timezone.localdate)
    due = models.DateField()
    total = models.PositiveIntegerField()
    monthly = models.BooleanField(default=False)
    paid_at = models.DateField(null=True, blank=True)
    doc_type = models.CharField(max_length=10, choices=DOC_TYPES, default='factura')
    net = models.PositiveIntegerField(null=True, blank=True)
    tax = models.PositiveIntegerField(null=True, blank=True)
    calculated = models.PositiveIntegerField(null=True, blank=True)
    extra_taxes = models.JSONField(default=list, blank=True)
    pay_method = models.CharField(max_length=10, choices=PAY_METHODS, blank=True)
    note = models.CharField(max_length=400, blank=True)
    receiver = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True, null=True)
    void_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=140, blank=True)
    file = models.FileField(upload_to='facturas/', storage=private_storage, blank=True)

    class Meta:
        ordering = ('due', 'id')


class BillLine(models.Model):
    """Detalle del documento. Con `ingredient` ingresa a bodega; sin él es un gasto."""
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='lines')
    ingredient = models.ForeignKey('stock.Ingredient', null=True, on_delete=models.PROTECT, related_name='+')
    description = models.CharField(max_length=140)
    kind = models.CharField(max_length=12, choices=Bill.KINDS, default='food')
    qty = models.DecimalField(max_digits=12, decimal_places=3)
    unit_name = models.CharField(max_length=40, blank=True)
    factor = models.DecimalField(max_digits=12, decimal_places=3, default=1)  # unidades base por cada `qty`
    price = models.DecimalField(max_digits=14, decimal_places=2)  # neto por `unit_name`
    net = models.PositiveIntegerField()
    taxes = models.JSONField(default=list, blank=True)
    expires = models.DateField(null=True)
    stocked = models.BooleanField(default=False)

    class Meta:
        ordering = ('id',)
