from collections import defaultdict
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.core.http import api, day_start, period, to_date, to_text, to_time
from apps.core.models import Config, Staff

from . import services
from .models import Checklist, ChecklistRun, Shift


def hours(delta):
    return round(delta.total_seconds() / 3600, 2)


@api('team', bump=('team',))
def roster(request, data):
    if request.method == 'POST':
        if data.get('delete'):
            Shift.objects.filter(pk=data['delete']).delete()
            return None
        user = get_user_model().objects.get(pk=data.get('user'))
        day, begin, finish = to_date(data.get('date'), 'Día', True), to_time(data.get('start'), 'Entrada'), to_time(data.get('end'), 'Salida')
        start = timezone.make_aware(datetime.combine(day, begin))
        end = timezone.make_aware(datetime.combine(day + timedelta(days=1 if finish <= begin else 0), finish))
        if Shift.objects.filter(user=user, start__lt=end, end__gt=start).exists():
            raise ValueError(f'{user.first_name or user.username} ya tiene un turno que se cruza con ese horario.')
        Shift.objects.create(user=user, start=start, end=end)
        return None
    today = timezone.localdate()
    monday = to_date(data.get('week')) or today
    monday -= timedelta(days=monday.weekday())
    begin, end = day_start(monday), day_start(monday + timedelta(days=7))
    shifts = list(Shift.objects.filter(start__gte=begin, start__lt=end))
    planned = defaultdict(float)
    for s in shifts:
        planned[s.user_id] += hours(s.end - s.start)
    # Personas atendidas por día y hora en las últimas 4 semanas → dotación sugerida de salón.
    from apps.salon.models import Order
    covers, first = defaultdict(int), None
    for opened, guests in Order.objects.filter(opened_at__gte=begin - timedelta(days=28), opened_at__lt=begin, channel__in=('salon', 'barra')).exclude(status='void').values_list('opened_at', 'guests'):
        local = timezone.localtime(opened)
        first = min(first or local.date(), local.date())
        for shift in (0, 1):  # una mesa ocupa en promedio dos bloques horarios
            covers[(local.weekday(), (local.hour + shift) % 24)] += guests
    weeks = max(1, min(4, -(-((monday - first).days) // 7))) if first else 1
    floor = {s.user_id for s in Staff.objects.filter(role='GARZON')}
    grid = []
    for day in range(7):
        for hour in range(24):
            expected = covers.get((day, hour), 0) / weeks
            if expected:
                moment = begin + timedelta(days=day, hours=hour, minutes=30)
                on = sum(1 for s in shifts if s.user_id in floor and s.start <= moment < s.end)
                grid.append({'day': day, 'hour': hour, 'guests': round(expected, 1), 'needed': max(1, round(expected / 18 + .3)), 'scheduled': on})
    limit = Config.get().weekly_hours
    return {'monday': monday, 'limit': limit, 'grid': grid, 'shifts': [{'id': s.pk, 'user': s.user_id, 'start': s.start, 'end': s.end} for s in shifts],
            'people': [{'id': s.user_id, 'name': s.name, 'role': s.get_role_display(), 'hours': round(planned[s.user_id], 1), 'over': planned[s.user_id] > limit}
                       for s in Staff.objects.filter(user__is_active=True).select_related('user').order_by('role', 'user__first_name')]}


@api('team', bump=('team',), methods=('POST',))
def copy_week(request, data):
    """Repite la semana anterior sobre la elegida, sin pisar turnos ya creados."""
    monday = to_date(data.get('week'), 'Semana', True)
    begin, made = day_start(monday), 0
    for s in Shift.objects.filter(start__gte=begin - timedelta(days=7), start__lt=begin):
        start, end = s.start + timedelta(days=7), s.end + timedelta(days=7)
        if not Shift.objects.filter(user=s.user, start__lt=end, end__gt=start).exists():
            Shift.objects.create(user=s.user, start=start, end=end)
            made += 1
    if not made:
        raise ValueError('No hay turnos en la semana anterior para copiar.')
    return {'made': made}


@api(bump=('team', 'salon'))
def checklists(request, data):
    """Listas de la jornada. Volver a firmar una corrige su firma; en otra jornada se firma de nuevo."""
    runs, opened = services.signed(), services.workday()[0] is not None
    if request.method == 'POST':
        row = Checklist.objects.get(pk=data.get('id'), active=True)
        if row.moment == 'close' and not opened:
            raise ValueError('El local ya está cerrado. Las listas de cierre se firman antes de cerrar la caja.')
        answers, alerts, clean = data.get('answers') or [], 0, []
        if len(answers) != len(row.items):
            raise ValueError('La lista cambió. Actualiza la pantalla.')
        for item, answer in zip(row.items, answers):
            if item.get('type') == 'temp':
                try:
                    value = float(str(answer).replace(',', '.'))
                except ValueError:
                    raise ValueError(f'Falta la temperatura: {item["text"]}.') from None
                ok = float(item.get('min', -100)) <= value <= float(item.get('max', 100))
                alerts += not ok
                clean.append(value)
            elif answer is not True:
                raise ValueError(f'Falta marcar: {item["text"]}.')
            else:
                clean.append(True)
        note = to_text(data.get('note'), 'Observación', 200, required=alerts > 0)
        run = runs.get(row.pk) or ChecklistRun(checklist=row, date=services.business_day())
        run.items, run.answers, run.alerts, run.note, run.user = row.items, clean, alerts, note, request.user
        run.save()
        return {'alerts': alerts}
    return {'open': opened, 'long': services.long_open(), 'rows': [{'id': c.pk, 'name': c.name, 'moment': c.moment, 'moment_name': c.get_moment_display(), 'items': c.items, 'required': c.required,
                      'done': {'by': who(runs[c.pk].user), 'at': runs[c.pk].at, 'alerts': runs[c.pk].alerts, 'answers': runs[c.pk].answers} if c.pk in runs else None}
                     for c in Checklist.objects.filter(active=True)]}


def who(user):
    return (user.first_name or user.username) if user else ''


def run_dict(r):
    return {'id': r.pk, 'date': r.date, 'at': r.at, 'name': r.checklist.name, 'moment': r.checklist.moment, 'moment_name': r.checklist.get_moment_display(),
            'by': who(r.user), 'alerts': r.alerts, 'note': r.note, 'items': r.items, 'answers': r.answers}


@api('team', methods=('GET',))
def history(request, data):
    """Listas firmadas en un período, con cada control y su respuesta."""
    *_, start, end = period(data, '30d')
    rows = ChecklistRun.objects.filter(date__gte=start, date__lte=end).select_related('checklist', 'user').order_by('-date', '-at')
    return {'rows': [run_dict(r) for r in rows[:500]]}


@api('team')
def bonuses(request, data):
    """Venta sugerida: unidades y bono por garzón."""
    from django.db.models import Count, Sum
    from apps.sales.models import SaleLine
    start, end, *_ = period(data, 'month')
    names = {s.user_id: s.name for s in Staff.objects.select_related('user')}
    rows = SaleLine.objects.filter(sale__voided_at=None, sale__at__gte=start, sale__at__lt=end, by__isnull=False).values('by').annotate(
        sold=Sum('net_amount'), bonus=Sum('bonus'), tickets=Count('sale', distinct=True)).order_by('-sold')
    return {'rows': [{'name': names.get(r['by'], '—'), 'sold': r['sold'], 'bonus': r['bonus'], 'average': round(r['sold'] / r['tickets'])} for r in rows]}
