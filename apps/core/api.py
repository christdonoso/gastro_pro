from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login, password_validation, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, F, Q, Sum
from django.http import HttpResponseNotModified
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie

from .http import api, can, reply, throttle, to_date, to_int, to_phone, to_text
from .models import Audit, Config, Pulse, Staff, audit

CONFIG_FIELDS = {
    'restaurant_name': 80, 'legal_name': 120, 'rut': 12, 'address': 160, 'welcome': 200, 'public_url': 200, 'review_url': 200,
}
CONFIG_NUMBERS = {
    'tip_rate': (0, 30), 'tip_floor_share': (0, 100), 'wait_alert': (3, 120), 'shift_hours': (4, 48), 'weekly_hours': (10, 48),
    'no_order_alert': (1, 120), 'counter_alert': (1, 240), 'booking_notice': (0, 480), 'kitchen_mid': (1, 120), 'kitchen_late': (2, 180),
    'bar_mid': (1, 120), 'bar_late': (2, 180), 'pickup_alert': (1, 60), 'rush_count': (1, 100),
}
CONFIG_NAMES = {
    'tip_rate': 'Propina sugerida', 'tip_floor_share': 'Parte para el salón', 'wait_alert': 'Espera máxima', 'shift_hours': 'Recordar el cierre de caja', 'weekly_hours': 'Jornada semanal',
    'no_order_alert': 'Mesa sin pedir', 'counter_alert': 'Venta de mostrador demorada', 'booking_notice': 'Mostrar la reserva', 'kitchen_mid': 'Cocina, amarillo', 'kitchen_late': 'Cocina, rojo',
    'bar_mid': 'Barra, amarillo', 'bar_late': 'Barra, rojo', 'pickup_alert': 'Producto sin retirar', 'rush_count': 'Alta demanda',
}


@login_required
@ensure_csrf_cookie
def shell(request):
    if not hasattr(request.user, 'staff'):
        if not request.user.is_superuser:
            return render(request, 'registration/login.html', {'form': None, 'blocked': True}, status=403)
        Staff.objects.create(user=request.user, role='ADMIN')
        return redirect('/')
    return render(request, 'app.html', {'me': me_dict(request.user), 'config': config_dict()})


@login_required
def comandero(request):
    """Dirección corta para los teléfonos."""
    return redirect('/#/comandero')


def me_dict(user):
    return {'id': user.pk, 'name': user.staff.name, 'role': user.staff.role, 'role_name': user.staff.get_role_display(),
            'caps': sorted(user.staff.caps)}


def config_dict(config=None):
    config = config or Config.get()
    data = {f: getattr(config, f) for f in (*CONFIG_FIELDS, *CONFIG_NUMBERS, 'consume_on', 'qr_ordering', 'fees')}
    data['points_rate'] = float(config.points_rate)
    return data


@api(methods=('GET',))
def pulse(request, data):
    """Consulta mínima: si nada cambió responde 304 sin cuerpo."""
    state = dict(Pulse.objects.values_list('topic', 'n'))
    tag = '"' + '-'.join(f'{k}{state[k]}' for k in sorted(state)) + '"'
    if request.headers.get('If-None-Match') == tag:
        response = HttpResponseNotModified()
    else:
        response = reply(state)
    response['ETag'] = tag
    response['X-Version'] = settings.VERSION
    response['Cache-Control'] = 'no-cache'
    return response


@api(methods=('POST',))
def switch(request, data):
    """Cambio rápido de usuario en un equipo compartido."""
    staff = Staff.objects.select_related('user').get(user_id=to_int(data.get('user'), 'Usuario'), user__is_active=True)
    throttle(f'pin:{staff.pk}', 5, 300)
    if not staff.check_pin(data.get('pin')):
        raise ValueError('PIN incorrecto.')
    login(request, staff.user, backend='django.contrib.auth.backends.ModelBackend')
    return {'ok': True}


@api()
def people(request, data):
    rows = Staff.objects.filter(user__is_active=True).select_related('user').order_by('user__first_name')
    return {'rows': [{'id': s.user_id, 'name': s.name, 'role': s.role, 'role_name': s.get_role_display(), 'pin': bool(s.pin)} for s in rows]}


@api('admin')
def staff(request, data):
    User = get_user_model()
    if request.method == 'GET':
        return {'rows': [{
            'id': s.user_id, 'username': s.user.username, 'first_name': s.user.first_name, 'last_name': s.user.last_name,
            'role': s.role, 'role_name': s.get_role_display(), 'hourly_cost': s.hourly_cost, 'active': s.user.is_active, 'last_login': s.user.last_login, 'has_pin': bool(s.pin), 'grants': s.grants, **profile_dict(s),
        } for s in Staff.objects.select_related('user').order_by('-user__is_active', 'user__first_name')],
            'grants': Staff.GRANTS, 'caps': {r: sorted(c) for r, c in Staff.CAPS.items()}}
    pk = data.get('id')
    user = User.objects.get(pk=pk) if pk else User()
    user.username = to_text(data.get('username'), 'Usuario', 150, True)
    user.first_name = to_text(data.get('first_name'), 'Nombre', 150, True)
    user.last_name = to_text(data.get('last_name'), 'Apellido', 150)
    user.email = to_text(data.get('email'), 'Correo', 254)
    active = bool(data.get('active', True))
    role = data.get('role')
    if role not in Staff.CAPS:
        raise ValueError('Selecciona un rol.')
    if user.pk == request.user.pk and (not active or role != 'ADMIN'):
        raise ValueError('No puedes quitarte a ti mismo el acceso de administrador.')
    user.is_active = active
    if data.get('password'):
        password_validation.validate_password(data['password'], user)
        user.set_password(data['password'])
    elif not pk:
        raise ValueError('Contraseña: es obligatoria para un usuario nuevo.')
    user.full_clean()
    user.save()
    profile = Staff.objects.filter(user=user).first() or Staff(user=user)
    profile.role, profile.hourly_cost = role, to_int(data.get('hourly_cost') or 0, 'Costo por hora', 0, 10**6)
    if data.get('pin'):
        profile.set_pin(data['pin'])
    if 'grants' in data:
        own = Staff.CAPS[role]
        profile.grants = {cap: bool(v) for cap, v in (data['grants'] or {}).items() if cap in Staff.GRANTS and bool(v) != (cap in own)}
    fill_profile(profile, data, PROFILE)
    profile.save()
    audit(request.user, 'Usuario guardado', f'{user.username} · {role}')


PROFILE = {'rut': 12, 'address': 160, 'position': 80, 'emergency_name': 100, 'phone': 20, 'emergency_phone': 20, 'employment': 10, 'birth_date': 0, 'hired': 0}


def profile_dict(s):
    return {'email': s.user.email, **{f: getattr(s, f) for f in PROFILE}}


def fill_profile(profile, data, fields):
    from apps.sales.services import clean_rut
    for field in fields:
        if field not in data:
            continue
        value = data[field]
        if field in ('birth_date', 'hired'):
            value = to_date(value, 'Fecha')
        elif field in ('phone', 'emergency_phone'):
            value = to_phone(value)
        elif field == 'rut':
            value = clean_rut(value) if value else ''
        else:
            value = to_text(value, field, PROFILE[field])
        setattr(profile, field, value)
    if profile.rut and Staff.objects.filter(rut=profile.rut).exclude(pk=profile.pk).exists():
        raise ValueError('Ese RUT ya pertenece a otra persona.')
    if profile.employment and profile.employment not in dict(Staff.EMPLOYMENT):
        raise ValueError('Selecciona el tipo de jornada.')


@api()
def profile(request, data):
    """Mi perfil: cada persona mantiene sus datos de contacto y su contraseña."""
    me = request.user.staff
    if request.method == 'POST':
        if data.get('password'):
            throttle(f'pwd:{me.pk}', 5, 300)
            if not request.user.check_password(data.get('current') or ''):
                raise ValueError('La contraseña actual no es correcta.')
            password_validation.validate_password(data['password'], request.user)
            request.user.set_password(data['password'])
            request.user.save()
            update_session_auth_hash(request, request.user)
            audit(request.user, 'Contraseña cambiada')
            return None
        request.user.first_name = to_text(data.get('first_name'), 'Nombre', 150, True)
        request.user.last_name = to_text(data.get('last_name'), 'Apellido', 150)
        request.user.email = to_text(data.get('email'), 'Correo', 254)
        request.user.full_clean()
        request.user.save()
        fields = ['phone', 'address', 'birth_date', 'emergency_name', 'emergency_phone']
        fill_profile(me, data, fields if me.rut else [*fields, 'rut'])  # un RUT ya registrado lo corrige administración
        if data.get('pin'):
            me.set_pin(data['pin'])
        me.save()
    return {'first_name': request.user.first_name, 'last_name': request.user.last_name, 'username': request.user.username, 'has_pin': bool(me.pin), 'role_name': me.get_role_display(), **profile_dict(me)}


@api(methods=('GET',))
def settings_now(request, data):
    """Parámetros vigentes, para que las pantallas abiertas los apliquen sin recargar."""
    return config_dict()


@api('admin', bump=('config', 'menu', 'salon'))
def config(request, data):
    row = Config.get()
    if request.method == 'POST':
        for field, limit in CONFIG_FIELDS.items():
            if field in data:
                setattr(row, field, to_text(data[field], field, limit))
        for field, (low, high) in CONFIG_NUMBERS.items():
            if field in data:
                setattr(row, field, to_int(data[field], CONFIG_NAMES[field], low, high))
        for area, name in (('kitchen', 'cocina'), ('bar', 'barra')):
            if getattr(row, f'{area}_mid') >= getattr(row, f'{area}_late'):
                raise ValueError(f'En {name}, el tiempo rojo debe ser mayor que el amarillo.')
        if 'points_rate' in data:
            row.points_rate = min(50, max(0, float(data['points_rate'])))
        if 'qr_ordering' in data:
            row.qr_ordering = bool(data['qr_ordering'])
        if 'consume_on' in data:
            row.consume_on = data['consume_on']
        if 'fees' in data:
            row.fees = {k: min(60, max(0, float(data['fees'].get(k) or 0))) for k in ('debit', 'credit', 'transfer', 'cash')}
        row.full_clean()
        row.save()
        audit(request.user, 'Configuración modificada')
    return config_dict(row)


@api('admin')
def audits(request, data):
    return {'rows': [{'at': a.at, 'user': a.user.get_full_name() or a.user.username if a.user else 'Sistema', 'action': a.action, 'detail': a.detail}
                     for a in Audit.objects.select_related('user')[:200]]}


@api()
def home(request, data):
    """Resumen de hoy, armado según lo que cada rol puede ver."""
    from apps.crm.models import Survey
    from apps.menu.models import Product
    from apps.purchasing.models import Bill
    from apps.salon.bookings import booking_day, today as booking_today
    from apps.salon.models import Booking, Line, Order, Table
    from apps.sales.models import CashSession, Sale
    from apps.sales.services import paid_between
    from apps.salon.services import open_sales
    from apps.stock.models import Ingredient, Lot
    from apps.team.services import business_day, day_begins, summary
    user, now, today = request.user, timezone.now(), business_day()
    start, live = day_begins(today), Order.objects.filter(status__in=Order.LIVE)
    cooking = Line.objects.filter(status__in=(Line.SENT, Line.COOKING), ticket__fired_at__isnull=False).exclude(order__status='void')
    shift = summary()
    out = {
        'cash_open': bool(CashSession.open_ids()), 'long': shift['long'], 'day': today,
        'tables': Table.objects.count(), 'busy': live.filter(table__isnull=False).count(),
        'guests': live.aggregate(t=Sum('guests'))['t'] or 0, 'orders_live': live.count(),
        'cooking': cooking.count(),
        'late': cooking.filter(ticket__fired_at__lt=now - timedelta(minutes=1) * 1).annotate(
            limit=F('product__cook_minutes')).values_list('ticket__fired_at', 'limit'),
        'bookings': [{'name': b.name, 'party': b.party, 'arrived': b.arrived, 'at': b.at, 'table': b.table.number if b.table else None}
                     for b in Booking.objects.filter(status='booked', at__gte=now - timedelta(minutes=90), at__lt=booking_day(booking_today())[1]).select_related('table')[:6]],
        'checklists': shift['lists'],
        'sold_out': list(Product.objects.filter(active=True).filter(Q(stock_out=True) | Q(paused=True)).values_list('name', flat=True)[:8]),
    }
    out['late'] = sum(1 for fired, limit in out['late'] if (now - fired).total_seconds() > limit * 60)
    if can(user, 'cash', 'finance'):
        def day(begin, end):
            paid = paid_between(begin, end)
            return {'sales': paid['net'], 'guests': paid['guests'], 'count': paid['count']}
        out['today'], out['last_week'] = day(start, now), day(day_begins(today - timedelta(days=7)), now - timedelta(days=7))
        hours = [0] * 24
        for at, s, d in Sale.objects.filter(voided_at=None, at__gte=start).values_list('at', 'subtotal', 'discount'):
            hours[timezone.localtime(at).hour] += s - d
        pending = open_sales()
        for x in pending:  # lo comandado cuenta en la hora en que se envió
            for r in x['rows']:
                hours[timezone.localtime(max(r['line'].created, start)).hour] += r['due']
        out['today']['open'] = sum(x['due'] for x in pending)
        opened = CashSession.objects.filter(day=today).order_by('opened_at').values_list('opened_at', flat=True).first()
        out['hours'], out['first_hour'] = hours, timezone.localtime(opened).hour if opened else 0
        out['rating'] = Survey.objects.filter(at__gte=now - timedelta(days=30)).aggregate(avg=Avg('rating'), n=Count('id'))
        out['bad_reviews'] = Survey.objects.filter(Survey.LOW, resolved=False).count()
    if can(user, 'stock', 'stock_ops'):
        out['low'] = [{'name': i.name, 'stock': i.stock, 'min': i.min_stock, 'unit': i.unit} for i in
                      Ingredient.objects.filter(active=True, min_stock__gt=0, stock__lte=F('min_stock'))[:8]]
        out['expiring'] = [{'name': l.ingredient.name, 'qty': l.quantity, 'unit': l.ingredient.unit, 'expires': l.expires} for l in
                           Lot.objects.filter(quantity__gt=0, expires__lte=timezone.localdate() + timedelta(days=2)).select_related('ingredient').order_by('expires')[:8]]
    if can(user, 'finance'):
        due = Bill.objects.filter(paid_at=None, void_at=None, due__lte=timezone.localdate() + timedelta(days=7)).aggregate(t=Sum('total'), n=Count('id'))
        out['bills'] = {'total': due['t'] or 0, 'count': due['n']}
    return out
