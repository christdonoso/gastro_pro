from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


class Shift(models.Model):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name='shifts')
    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField()

    class Meta:
        ordering = ('start', 'id')


class Checklist(models.Model):
    """`items`: [{'text': str, 'type': 'check'|'temp', 'min': n, 'max': n}]"""
    MOMENTS = [('open', 'Apertura'), ('close', 'Cierre')]
    name = models.CharField(max_length=80)
    moment = models.CharField(max_length=5, choices=MOMENTS)
    items = models.JSONField(default=list)
    required = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ('-moment', 'name')


class ChecklistRun(models.Model):
    checklist = models.ForeignKey(Checklist, on_delete=models.CASCADE, related_name='runs')
    date = models.DateField()
    items = models.JSONField(default=list)  # copia de los controles tal como se firmaron
    answers = models.JSONField(default=list)
    alerts = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name='+')
    at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-at',)
