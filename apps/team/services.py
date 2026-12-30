"""Jornada: va desde que se abre la primera caja hasta que se cierra la última, aunque termine al día siguiente.

Todo lo vendido pertenece al día en que se abrió la caja. Nada se corta ni se cierra solo a medianoche.
Las listas de apertura y cierre valen para una sola jornada."""
from datetime import datetime, time, timedelta

from django.db.models import Max, Min
from django.utils import timezone

from .models import Checklist, ChecklistRun

DAWN = 6  # quien vuelve a abrir la caja antes de esta hora continúa la jornada que acaba de cerrar


def business_day():
    """Fecha de la jornada en curso: la del día en que se abrió la caja."""
    from apps.sales.models import CashSession  # ventas depende de equipo: se importa aquí para no cruzarlos
    current = CashSession.objects.filter(closed_at=None).aggregate(v=Min('day'))['v']
    if current:
        return current
    now = timezone.localtime()
    yesterday = now.date() - timedelta(days=1)
    if now.hour < DAWN and CashSession.objects.filter(day=yesterday).exists() and not CashSession.objects.filter(day=now.date()).exists():
        return yesterday
    return now.date()


def day_begins(day):
    """Instante en que comienza la jornada de `day`: a medianoche, o cuando cerró la anterior si siguió atendiendo de madrugada."""
    from apps.sales.models import CashSession
    begins, earlier = timezone.make_aware(datetime.combine(day, time.min)), CashSession.objects.filter(day__lt=day)
    if earlier.filter(closed_at=None).exists():
        return max(begins, timezone.now() + timedelta(minutes=1))
    closed = earlier.aggregate(v=Max('closed_at'))['v']
    return max(begins, closed) if closed else begins


def workday(session=None):
    """(inicio, cierre anterior) de la jornada de `session` o de la actual. Sin cajas abiertas, `inicio` es None."""
    from apps.sales.models import CashSession  # ventas depende de equipo: se importa aquí para no cruzarlos
    start = session.opened_at if session else CashSession.objects.filter(closed_at=None).aggregate(v=Min('opened_at'))['v']
    if not start:
        return None, CashSession.objects.aggregate(v=Max('closed_at'))['v']
    while earlier := CashSession.objects.filter(opened_at__lt=start, closed_at__gte=start).aggregate(v=Min('opened_at'))['v']:
        start = earlier
    return start, CashSession.objects.filter(closed_at__lt=start).aggregate(v=Max('closed_at'))['v']


def opening_runs(start, previous):
    runs = ChecklistRun.objects.filter(checklist__moment='open', at__gte=(start or timezone.now()) - timedelta(hours=14))
    return runs.filter(at__gt=previous) if previous else runs


def signed():
    """Listas ya firmadas en la jornada actual: {lista: firma}."""
    start, previous = workday()
    runs = list(opening_runs(start, previous).select_related('user').order_by('at'))
    if start:
        runs += ChecklistRun.objects.filter(checklist__moment='close', at__gte=start).select_related('user').order_by('at')
    return {r.checklist_id: r for r in runs}


def pending(moment):
    done = signed()
    return [c for c in Checklist.objects.filter(active=True, required=True, moment=moment) if c.pk not in done]


def require_lists(moment):
    missing = pending(moment)
    if missing:
        raise ValueError(f'Antes de {"abrir" if moment == "open" else "cerrar"} falta completar: {", ".join(c.name for c in missing)}.')


def long_open():
    """Horas que lleva abierta la jornada, solo si pasan de lo habitual. Es un recordatorio: nunca impide atender ni cierra la caja."""
    from apps.core.models import Config
    start = workday()[0]
    hours = int((timezone.now() - start).total_seconds() // 3600) if start else 0
    return hours if hours >= Config.get().shift_hours else 0


def summary():
    """Lo que las pantallas necesitan para explicar por qué el local está cerrado."""
    done = signed()
    return {'long': long_open(), 'lists': [{'id': c.pk, 'name': c.name, 'moment': c.moment, 'done': c.pk in done}
                                            for c in Checklist.objects.filter(active=True, required=True)]}
