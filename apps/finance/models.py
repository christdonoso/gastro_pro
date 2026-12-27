from django.db import models


class Deposit(models.Model):
    """Abono en la cuenta bancaria. `sales_date` es el día de venta que liquida."""
    METHODS = [('card', 'Tarjetas'), ('transfer', 'Transferencias'), ('cash', 'Efectivo depositado')]
    method = models.CharField(max_length=8, choices=METHODS)
    sales_date = models.DateField(db_index=True)
    date = models.DateField()
    amount = models.PositiveIntegerField()
    reference = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ('-date', '-id')
