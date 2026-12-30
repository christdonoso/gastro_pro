"""Capa HTTP mínima: JSON de entrada y salida, permisos, transacción y errores en español."""
import json
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.http.response import HttpResponseBase
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_time

from .models import Pulse


class Forbidden(Exception):
    pass


class Encoder(json.JSONEncoder):
    def default(self, value):
        if isinstance(value, Decimal):
            return int(value) if value == value.to_integral_value() else float(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, time):
            return value.strftime('%H:%M')
        if isinstance(value, set):
            return sorted(value)
        return super().default(value)


def reply(data, status=200):
    response = HttpResponse(
        json.dumps(data, cls=Encoder, ensure_ascii=False, separators=(',', ':')),
        content_type='application/json', status=status,
    )
    response['Cache-Control'] = 'no-store'
    return response


def fail(message, status=400):
    return JsonResponse({'error': message}, status=status)


def can(user, *caps):
    staff = getattr(user, 'staff', None)
    return bool(staff) and any(cap in staff.caps for cap in caps)


def need(user, *caps):
    if not can(user, *caps):
        raise Forbidden


def api(*caps, bump=(), public=False, methods=('GET', 'POST')):
    """Convierte `f(request, data, ...)` en endpoint. Basta tener una de las capacidades `caps`."""
    def decorate(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                return fail('Método no permitido.', 405)
            if not public:
                if not request.user.is_authenticated or not hasattr(request.user, 'staff'):
                    return fail('Tu sesión terminó. Vuelve a entrar.', 401)
                if caps and not can(request.user, *caps):
                    return fail('Tu rol no tiene permiso para esta acción.', 403)
            try:
                if request.method == 'GET':
                    return as_response(view(request, request.GET, *args, **kwargs))
                data = json.loads(request.body or '{}') if 'json' in (request.content_type or '') else request.POST
                if not isinstance(data, dict):
                    raise ValueError('Solicitud inválida.')
                with transaction.atomic():
                    result = view(request, data, *args, **kwargs)
                    if bump:
                        Pulse.bump(*bump)
                return as_response(result)
            except Forbidden:
                return fail('Tu rol no tiene permiso para esta acción.', 403)
            except json.JSONDecodeError:
                return fail('Solicitud inválida.')
            except ValidationError as error:
                return fail(' '.join(error.messages))
            except (InvalidOperation, OverflowError):
                return fail('Hay un número inválido.')
            except ValueError as error:
                return fail(str(error))
            except ObjectDoesNotExist:
                return fail('El registro ya no existe. Actualiza la pantalla.', 404)
            except ProtectedError:
                return fail('No se puede eliminar porque tiene historial asociado. Desactívalo en su lugar.')
            except IntegrityError:
                return fail('Ya existe un registro con esos datos.')
        return wrapper
    return decorate


def as_response(result):
    return result if isinstance(result, HttpResponseBase) else reply({'ok': True} if result is None else result)


# --- Lectura de datos -------------------------------------------------------

def to_int(value, label, low=0, high=10**10):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{label}: ingresa un número entero.') from None
    if not low <= number <= high:
        raise ValueError(f'{label}: debe estar entre {low} y {high}.')
    return number


def to_dec(value, label, positive=False, high=10**8):
    try:
        number = Decimal(str(value).replace(',', '.')).quantize(Decimal('0.001'))
    except (InvalidOperation, TypeError):
        raise ValueError(f'{label}: ingresa un número.') from None
    if not number.is_finite() or number < 0 or number > high or (positive and number == 0):
        raise ValueError(f'{label}: debe ser {"mayor que cero" if positive else "cero o más"}.')
    return number


def to_date(value, label='Fecha', required=False):
    if not value and not required:
        return None
    try:
        parsed = parse_date(str(value))
    except ValueError:
        parsed = None
    if not parsed:
        raise ValueError(f'{label}: fecha inválida.')
    return parsed


def to_datetime(value, label='Fecha y hora'):
    try:
        parsed = parse_datetime(str(value))
    except ValueError:
        parsed = None
    if not parsed:
        raise ValueError(f'{label}: valor inválido.')
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


def to_time(value, label='Hora'):
    try:
        parsed = parse_time(str(value))
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValueError(f'{label}: hora inválida.')
    return parsed


def to_text(value, label, limit=120, required=False):
    text = str(value or '').strip()
    if required and not text:
        raise ValueError(f'Falta completar: {label}.')
    return text[:limit]


def to_phone(value, required=False):
    """Normaliza a formato chileno 569XXXXXXXX cuando corresponde."""
    digits = re.sub(r'\D', '', str(value or ''))
    if not digits and not required:
        return ''
    if len(digits) == 8:
        digits = '9' + digits
    if len(digits) == 9:
        digits = '56' + digits
    if not 10 <= len(digits) <= 15:
        raise ValueError('Ingresa un teléfono válido, por ejemplo 9 1234 5678.')
    return digits


def period(data, default='today', calendar=False):
    """Rango [desde, hasta) a partir de `range` o de `from`/`to`.

    Los días son jornadas: lo vendido de madrugada queda en el día en que se abrió la caja. `calendar` corta a medianoche.
    """
    from datetime import timedelta
    from apps.team.services import business_day, day_begins
    today = timezone.localdate() if calendar else business_day()
    if data.get('from'):
        start, end = to_date(data['from'], 'Desde', True), to_date(data.get('to') or data['from'], 'Hasta', True)
    else:
        name = data.get('range', default)
        start = {'today': today, 'yesterday': today - timedelta(days=1), 'week': today - timedelta(days=6),
                 'month': today.replace(day=1), '30d': today - timedelta(days=29)}.get(name, today)
        end = start if name == 'yesterday' else today
    if end < start:
        raise ValueError('El rango de fechas está invertido.')
    begins = day_start if calendar else day_begins
    return begins(start), begins(end + timedelta(days=1)), start, end


def day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def throttle(key, limit, seconds):
    """Freno simple para endpoints públicos y PIN."""
    full = f'thr:{key}'
    cache.add(full, 0, seconds)
    try:
        count = cache.incr(full)
    except ValueError:
        cache.set(full, 1, seconds)
        count = 1
    if count > limit:
        raise ValueError('Demasiados intentos. Espera un momento y vuelve a probar.')
