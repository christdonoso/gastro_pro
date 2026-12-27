"""Jornada: va desde que se abre la primera caja hasta que se cierra la última.
Las listas de apertura y cierre valen para una sola jornada, aunque se abra dos veces en un día o se cierre pasada la medianoche."""
from django.db.models import Max, Min
from django.utils import timezone

from .models import Checklist, ChecklistRun

DAY_STARTS = 6  # desde esta hora, una caja abierta el día anterior se considera olvidada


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
    runs = ChecklistRun.objects.filter(checklist__moment='open', date__gte=timezone.localdate(start or timezone.now()))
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


def overdue():
    """La jornada quedó abierta de un día para otro: hay que cerrarla antes de seguir comandando."""
    start, now = workday()[0], timezone.localtime()
    return bool(start) and timezone.localdate(start) < now.date() and now.hour >= DAY_STARTS


def summary():
    """Lo que las pantallas necesitan para explicar por qué el local está cerrado."""
    done = signed()
    return {'overdue': overdue(), 'lists': [{'id': c.pk, 'name': c.name, 'moment': c.moment, 'done': c.pk in done}
                                            for c in Checklist.objects.filter(active=True, required=True)]}
