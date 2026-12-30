"""Aspecto y funciones de la carta digital: valores por defecto, opciones válidas y limpieza de lo que se guarda."""
import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from apps.core.http import to_int, to_phone, to_text, to_time

TAGS = ('sin_gluten', 'sin_lactosa', 'vegetariano', 'vegano', 'picante')
LANGS = ('en',)

DEFAULTS = {
    # Aspecto
    'head': '#000000', 'back': '#1C1410', 'panel': '#0B0B0D', 'accent': '#C98A2B', 'ink': '#FFFFFF', 'text': '#A8A29E',
    'texture': 'ladrillo', 'strip': 'madera', 'font': 'moderna', 'upper': True, 'radius': 12, 'cover': 'cuadrada', 'cover_text': True,
    # Funciones
    'menu': 'desplegable', 'first': False, 'dish': 'fila', 'seconds': 5, 'stars': True, 'tabs': True, 'search': True, 'filters': True,
    'sold_out': False, 'call': True, 'langs': [],
    # Aviso emergente
    'pop_on': False, 'pop_title': '', 'pop_text': '', 'pop_product': None, 'pop_days': [], 'pop_start': None, 'pop_end': None,
    # Contacto
    'instagram': '', 'facebook': '', 'tiktok': '', 'whatsapp': '', 'web': '', 'show_address': True,
}
COLORS = ('head', 'back', 'panel', 'accent', 'ink', 'text')
CHOICES = {
    'texture': ('lisa', 'ladrillo', 'ladrillo_blanco', 'madera', 'madera_clara', 'pizarra', 'lino', 'foto'),
    'strip': ('lisa', 'ladrillo', 'ladrillo_blanco', 'madera', 'madera_clara', 'pizarra', 'lino'),
    'font': ('moderna', 'elegante', 'redonda', 'condensada', 'artesanal'),
    'cover': ('cuadrada', 'horizontal', 'baja'),
    'menu': ('desplegable', 'abierta'),
    'dish': ('fila', 'grilla', 'simple'),
}
TEXTS = {'pop_title': ('Título del aviso', 80), 'pop_text': ('Texto del aviso', 300)}


def style(config):
    """Ajustes guardados sobre los valores por defecto."""
    saved = DEFAULTS | {k: v for k, v in (config.carta or {}).items() if k in DEFAULTS}
    return saved | {'langs': [x for x in saved['langs'] if x in LANGS]}


def handle(value, label):
    """Usuario de una red social; acepta también el enlace completo."""
    value = to_text(value, label, 200).rstrip('/')
    value = re.sub(r'[?#].*$', '', value).rstrip('/').rsplit('/', 1)[-1].lstrip('@')
    if value and not re.fullmatch(r'[\w.\-]{1,60}', value):
        raise ValueError(f'{label}: escribe solo el nombre de usuario.')
    return value


def clean(data, current):
    """Valida solo lo que llega; lo demás conserva su valor."""
    out = dict(current)
    for key, value in data.items():
        if key not in DEFAULTS:
            continue
        if key in COLORS:
            if not re.fullmatch(r'#[0-9A-Fa-f]{6}', str(value)):
                raise ValueError('Uno de los colores no es válido.')
        elif key in CHOICES:
            if value not in CHOICES[key]:
                raise ValueError('Una de las opciones de la carta no es válida.')
        elif key in TEXTS:
            value = to_text(value, *TEXTS[key])
        elif key == 'radius':
            value = to_int(value, 'Esquinas', 0, 28)
        elif key == 'seconds':
            value = to_int(value, 'Segundos por foto', 0, 30)
        elif key == 'langs':
            value = [x for x in LANGS if x in (value or [])]
        elif key == 'pop_days':
            value = sorted({to_int(x, 'Día', 0, 6) for x in value or []})
        elif key == 'pop_product':
            value = to_int(value, 'Producto') if value else None
        elif key in ('pop_start', 'pop_end'):
            value = to_time(value, 'Horario del aviso').strftime('%H:%M') if value else None
        elif key in ('instagram', 'facebook', 'tiktok'):
            value = handle(value, key.capitalize())
        elif key == 'whatsapp':
            value = to_phone(value) if value else ''
        elif key == 'web':
            value = to_text(value, 'Sitio web', 200)
            if value:
                value = value if '://' in value else f'https://{value}'
                try:
                    URLValidator(schemes=('http', 'https'))(value)
                except ValidationError:
                    raise ValueError('Sitio web: la dirección no es válida.') from None
        else:
            value = bool(value)
        out[key] = value
    return out


def check_tags(value):
    if not isinstance(value, list) or any(v not in TAGS for v in value):
        raise ValidationError('Etiqueta de producto desconocida.')


def check_i18n(value):
    """{'en': {'name': …, 'description': …}}"""
    if not isinstance(value, dict) or any(k not in LANGS or not isinstance(v, dict) for k, v in value.items()):
        raise ValidationError('Traducción con formato inválido.')
    for texts in value.values():
        if any(k not in ('name', 'description') or not isinstance(t, str) or len(t) > 400 for k, t in texts.items()):
            raise ValidationError('Una traducción es demasiado larga.')
